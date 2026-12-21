"""
PayGuard Backend – Transaction Service
========================================
Core business logic: creates transactions, runs ML predictions via a unified
non-blocking batch inference + SHAP pipeline, stores results, supports review
decisions, and generates dashboard analytics.
"""

import asyncio
import json
import math
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, insert, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.config import get_settings
from src.core.models import Alert, Feedback, Log, Prediction, RiskScore, Transaction, User

settings = get_settings()

# Add ML scripts to path for model loading
_ml_scripts_dir = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "scripts")
)
if _ml_scripts_dir not in sys.path:
    sys.path.insert(0, _ml_scripts_dir)


def _extract_shap_fields(raw: Any) -> tuple[Optional[dict[str, float]], Optional[str]]:
    """
    Normalize stored SHAP data across both nested and legacy flat DB shapes.

    Returns:
        (sorted_flat_shap_dict_or_None, prediction_explanation_summary_or_None)
    """
    if not isinstance(raw, dict) or not raw:
        return None, None

    summary: Optional[str] = None
    source: dict[str, Any]

    if "all_shap_values" in raw and isinstance(raw["all_shap_values"], dict):
        source = raw["all_shap_values"]
        raw_summary = raw.get("prediction_explanation")
        if isinstance(raw_summary, str) and raw_summary.strip():
            summary = raw_summary
    else:
        source = raw

    cleaned: dict[str, float] = {}
    for k, v in source.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fv = float(v)
            if math.isfinite(fv):
                cleaned[str(k)] = fv

    if not cleaned:
        return None, summary

    sorted_cleaned = dict(sorted(cleaned.items(), key=lambda item: abs(item[1]), reverse=True))
    return sorted_cleaned, summary


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcard characters in user search strings."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_utc(ts: datetime) -> datetime:
    """Convert naive or aware datetime to UTC-aware datetime."""
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _demo_fallback_results(tx_ids: list[str]) -> list[Any]:
    """Generate non-production demo predictions when ML models are unavailable."""
    import random

    class _Result:
        pass

    results = []
    for tx_id in tx_ids:
        r = _Result()
        r.transaction_id = tx_id
        r.anomaly_score = round(random.uniform(-0.5, 0.5), 4)
        r.is_anomaly = random.random() < 0.1
        r.fraud_probability = round(random.uniform(0, 0.3), 4)
        r.risk_score = random.randint(5, 35)
        r.risk_level = "safe"
        r.prediction = "approved"
        r.confidence = round(random.uniform(0.7, 0.99), 4)
        r.model_version = "demo"
        r.feature_contributions = None
        results.append(r)
    return results


class TransactionService:
    """Handles transaction processing, ML prediction orchestration, and analytics."""

    _predictor = None  # Singleton predictor instance

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @classmethod
    def _get_predictor(cls):
        """Lazy-load the ML predictor (singleton) with configured block threshold."""
        if cls._predictor is None:
            try:
                from preprocessing import DataPreprocessor  # type: ignore
                from feature_engineering import FeatureEngineer  # type: ignore

                # Patch __main__ so joblib can deserialize Preprocessor.pkl
                import __main__
                __main__.DataPreprocessor = DataPreprocessor
                __main__.FeatureEngineer = FeatureEngineer

                from predict import FraudPredictor  # type: ignore
                models_dir = os.path.abspath(
                    os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "models")
                )
                cls._predictor = FraudPredictor.load(
                    models_dir,
                    block_threshold=settings.FRAUD_BLOCK_THRESHOLD,
                )
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"  [WARN] ML models not loaded: {e}")
                cls._predictor = None
        return cls._predictor

    @classmethod
    def _require_predictor_or_fallback(cls):
        """Return loaded predictor, or fail closed (503) in production."""
        predictor = cls._get_predictor()
        if predictor is None and settings.ENVIRONMENT.lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="ML inference models are currently unavailable.",
            )
        return predictor

    @staticmethod
    def _build_ml_payload(tx_id: str, user_id: int, data: dict, default_ts: str) -> dict[str, Any]:
        """Normalize transaction input for the ML pipeline, including user_id."""
        payload: dict[str, Any] = {
            "transaction_id": tx_id,
            "user_id": str(user_id),
            "timestamp": data.get("timestamp") or default_ts,
        }
        for k, v in data.items():
            if k in ("timestamp", "user_id", "transaction_id"):
                continue
            if isinstance(v, str):
                payload[k] = v.lower()
            else:
                payload[k] = v
        return payload

    async def _fetch_user_history(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        """
        Fetch the most recent `limit` transactions for the user, returned in
        chronological order (oldest -> newest) for behavioral feature extraction.
        """
        history_result = await self.db.execute(
            select(Transaction)
            .where(Transaction.user_id == user_id)
            .order_by(Transaction.timestamp.desc())
            .limit(limit)
        )
        history_txs = list(reversed(history_result.scalars().all()))

        return [
            {
                "transaction_id": tx.transaction_id,
                "user_id": str(user_id),
                "payment_type": tx.payment_type,
                "amount": tx.amount,
                "merchant_category": tx.merchant_category,
                "merchant_id": tx.merchant_id,
                "location_city": tx.location_city,
                "location_lat": tx.location_lat,
                "location_lng": tx.location_lng,
                "device_type": tx.device_type,
                "ip_address": tx.ip_address,
                "os_type": tx.os_type,
                "bank_name": tx.bank_name,
                "timestamp": tx.timestamp.isoformat() if tx.timestamp else None,
            }
            for tx in history_txs
        ]

    @staticmethod
    def _build_alert(user_id: int, tx_db_id: int, amount: float, risk_score: int, risk_level: str, created_at: datetime) -> Optional[dict[str, Any]]:
        """Build alert record dict for high-risk or suspicious transactions."""
        if risk_level == "fraud":
            return {
                "user_id": user_id,
                "transaction_id": tx_db_id,
                "alert_type": "fraud_detected",
                "message": (
                    f"High-risk transaction detected! "
                    f"Amount: ₹{amount:,.2f} | "
                    f"Risk Score: {risk_score}/100 | "
                    f"Status: BLOCKED"
                ),
                "is_read": False,
                "created_at": created_at,
            }
        if risk_level == "medium":
            return {
                "user_id": user_id,
                "transaction_id": tx_db_id,
                "alert_type": "suspicious",
                "message": (
                    f"Suspicious transaction flagged. "
                    f"Amount: ₹{amount:,.2f} | "
                    f"Risk Score: {risk_score}/100"
                ),
                "is_read": False,
                "created_at": created_at,
            }
        return None

    async def create_and_predict(
        self,
        user: User,
        data: dict,
        commit: bool = True,
        history_data: list[dict] | None = None,
    ) -> dict[str, Any]:
        """
        Full single-transaction pipeline using the unified predict_batch path:
          1. Validate ML predictor availability (fail closed 503 in prod)
          2. Fetch recent history chronologically
          3. Run ML + SHAP prediction off the event loop via asyncio.to_thread
          4. Persist transaction, prediction, risk score, alert, and log
          5. Commit cleanly once (if commit=True)
        """
        predictor = self._require_predictor_or_fallback()
        tx_id = f"TXN{uuid.uuid4().hex[:12].upper()}"
        now = datetime.now(timezone.utc)
        now_naive = now.replace(tzinfo=None)

        if history_data is None:
            history_data = await self._fetch_user_history(user.id, limit=50)

        tx_data = self._build_ml_payload(tx_id, user.id, data, now.isoformat())

        if predictor is not None:
            pred_list = await asyncio.to_thread(
                predictor.predict_batch, [tx_data], history_data
            )
            result = pred_list[0]
        else:
            result = _demo_fallback_results([tx_id])[0]

        raw_shap = getattr(result, "feature_contributions", None)
        if not isinstance(raw_shap, dict):
            raw_shap = None

        # Persist transaction record with final predicted status
        transaction = Transaction(
            user_id=user.id,
            transaction_id=tx_id,
            payment_type=data["payment_type"],
            amount=data["amount"],
            merchant_category=data["merchant_category"],
            merchant_id=data["merchant_id"],
            location_city=data["location_city"],
            location_lat=data["location_lat"],
            location_lng=data["location_lng"],
            device_type=data["device_type"],
            ip_address=data["ip_address"],
            os_type=data["os_type"],
            bank_name=data["bank_name"],
            status=result.prediction,
        )
        self.db.add(transaction)
        await self.db.flush()

        prediction = Prediction(
            transaction_id=transaction.id,
            anomaly_score=float(result.anomaly_score),
            is_anomaly=bool(result.is_anomaly),
            fraud_probability=float(result.fraud_probability),
            risk_score=int(result.risk_score),
            risk_level=result.risk_level,
            prediction=result.prediction,
            confidence=float(result.confidence),
            model_version=result.model_version,
            shap_explanation=raw_shap,
        )
        self.db.add(prediction)
        await self.db.flush()

        self.db.add(RiskScore(
            prediction_id=prediction.id,
            score=int(result.risk_score),
            risk_level=result.risk_level,
            threshold_applied=settings.FRAUD_BLOCK_THRESHOLD,
        ))

        alert_dict = self._build_alert(
            user_id=user.id,
            tx_db_id=transaction.id,
            amount=data["amount"],
            risk_score=int(result.risk_score),
            risk_level=result.risk_level,
            created_at=now_naive,
        )
        if alert_dict:
            self.db.add(Alert(**alert_dict))

        self.db.add(Log(
            action="prediction",
            user_id=user.id,
            details=json.dumps({
                "transaction_id": tx_id,
                "risk_score": int(result.risk_score),
                "prediction": result.prediction,
            }),
        ))

        if commit:
            await self.db.commit()

        shap_flat, shap_summary = _extract_shap_fields(raw_shap)

        return {
            "transaction_id": tx_id,
            "anomaly_score": float(result.anomaly_score),
            "is_anomaly": bool(result.is_anomaly),
            "fraud_probability": float(result.fraud_probability),
            "risk_score": int(result.risk_score),
            "risk_level": result.risk_level,
            "prediction": result.prediction,
            "confidence": float(result.confidence),
            "model_version": result.model_version,
            "shap_explanation": shap_flat,
            "shap_summary": shap_summary,
            "timestamp": now,
        }

    async def get_user_transactions(
        self,
        user_id: int,
        page: int = 1,
        per_page: int = 20,
        search: Optional[str] = None,
        status_filter: Optional[str] = None,
    ) -> dict:
        """Get paginated, optionally filtered transaction history for a user."""
        offset = (page - 1) * per_page

        conditions = [Transaction.user_id == user_id]
        if status_filter:
            conditions.append(Transaction.status == status_filter)
        if search and search.strip():
            pattern = f"%{_escape_like(search.strip().lower())}%"
            conditions.append(
                or_(
                    func.lower(Transaction.transaction_id).like(pattern, escape="\\"),
                    func.lower(Transaction.merchant_id).like(pattern, escape="\\"),
                    func.lower(Transaction.merchant_category).like(pattern, escape="\\"),
                    func.lower(Transaction.location_city).like(pattern, escape="\\"),
                    func.lower(Transaction.bank_name).like(pattern, escape="\\"),
                )
            )

        # Total count
        count_result = await self.db.execute(
            select(func.count()).select_from(Transaction).where(*conditions)
        )
        total = count_result.scalar() or 0

        # Fetch transactions with predictions
        result = await self.db.execute(
            select(Transaction)
            .options(selectinload(Transaction.prediction))
            .where(*conditions)
            .order_by(Transaction.timestamp.desc())
            .offset(offset)
            .limit(per_page)
        )
        transactions = result.scalars().all()

        items = []
        for tx in transactions:
            shap_raw = tx.prediction.shap_explanation if tx.prediction else None
            shap_flat, shap_summary = _extract_shap_fields(shap_raw)
            items.append({
                "id": tx.id,
                "transaction_id": tx.transaction_id,
                "payment_type": tx.payment_type,
                "amount": tx.amount,
                "merchant_category": tx.merchant_category,
                "merchant_id": tx.merchant_id,
                "bank_name": tx.bank_name,
                "location_city": tx.location_city,
                "status": tx.status,
                "timestamp": tx.timestamp,
                "risk_score": tx.prediction.risk_score if tx.prediction else None,
                "risk_level": tx.prediction.risk_level if tx.prediction else None,
                "shap_explanation": shap_flat,
                "shap_summary": shap_summary,
            })

        return {
            "transactions": items,
            "total": total,
            "page": page,
            "per_page": per_page,
        }

    async def review_transaction(
        self,
        user: User,
        transaction_id: str,
        decision: str,
        comment: Optional[str] = None,
    ) -> dict[str, Any]:
        """Manually approve or block a transaction and record analyst feedback."""
        result = await self.db.execute(
            select(Transaction)
            .options(selectinload(Transaction.prediction))
            .where(Transaction.transaction_id == transaction_id)
        )
        tx = result.scalar_one_or_none()

        if tx is None or (tx.user_id != user.id and user.role not in ("admin", "analyst")):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Transaction not found",
            )

        if decision == "approve":
            new_status = "approved"
            correct_label = 0
        else:
            new_status = "blocked"
            correct_label = 1

        previous_status = tx.status
        tx.status = new_status

        feedback_recorded = False
        if tx.prediction is not None:
            self.db.add(Feedback(
                prediction_id=tx.prediction.id,
                user_id=user.id,
                correct_label=correct_label,
                comment=comment,
            ))
            feedback_recorded = True

        self.db.add(Log(
            action="transaction_review",
            user_id=user.id,
            details=json.dumps({
                "transaction_id": tx.transaction_id,
                "previous_status": previous_status,
                "new_status": new_status,
                "decision": decision,
                "comment": comment,
            }),
        ))

        await self.db.commit()

        return {
            "transaction_id": tx.transaction_id,
            "status": new_status,
            "decision": decision,
            "feedback_recorded": feedback_recorded,
            "comment": comment,
        }

    async def get_dashboard_stats(self, user_id: int, time_range: str = "7d") -> dict:
        """Generate dashboard statistics and real time-bucketed activity series."""
        total = (await self.db.execute(
            select(func.count()).select_from(Transaction).where(
                Transaction.user_id == user_id
            )
        )).scalar() or 0

        total_fraud = (await self.db.execute(
            select(func.count()).select_from(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.status == "blocked",
            )
        )).scalar() or 0

        total_approved = (await self.db.execute(
            select(func.count()).select_from(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.status == "approved",
            )
        )).scalar() or 0

        avg_risk = (await self.db.execute(
            select(func.avg(Prediction.risk_score))
            .join(Transaction)
            .where(Transaction.user_id == user_id)
        )).scalar() or 0.0

        alerts_result = await self.db.execute(
            select(Alert)
            .where(Alert.user_id == user_id)
            .order_by(Alert.created_at.desc())
            .limit(5)
        )
        recent_alerts = [
            {
                "id": a.id,
                "type": a.alert_type,
                "message": a.message,
                "is_read": a.is_read,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in alerts_result.scalars().all()
        ]

        risk_dist = {"safe": 0, "medium": 0, "fraud": 0}
        dist_result = await self.db.execute(
            select(Prediction.risk_level, func.count())
            .join(Transaction)
            .where(Transaction.user_id == user_id)
            .group_by(Prediction.risk_level)
        )
        for level, count in dist_result.all():
            if level in risk_dist:
                risk_dist[level] = count

        # Compute real time-bucketed daily/hourly series in Python (SQLite + Postgres safe)
        now_utc = datetime.now(timezone.utc)
        buckets: dict[str, dict[str, Any]] = {}

        if time_range == "24h":
            start_utc = now_utc.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
            for i in range(24):
                bucket_dt = start_utc + timedelta(hours=i)
                key = bucket_dt.strftime("%Y-%m-%d %H:00")
                buckets[key] = {
                    "date": bucket_dt.strftime("%H:00"),
                    "approved": 0,
                    "blocked": 0,
                    "review": 0,
                    "volume": 0.0,
                }
        else:
            days = 30 if time_range == "30d" else 7
            start_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
            for i in range(days):
                bucket_dt = start_utc + timedelta(days=i)
                key = bucket_dt.strftime("%Y-%m-%d")
                buckets[key] = {
                    "date": key,
                    "approved": 0,
                    "blocked": 0,
                    "review": 0,
                    "volume": 0.0,
                }

        cutoff_param = start_utc.replace(tzinfo=None) if "sqlite" in settings.DATABASE_URL.lower() else start_utc
        window_rows = (await self.db.execute(
            select(Transaction.timestamp, Transaction.status, Transaction.amount)
            .where(
                Transaction.user_id == user_id,
                Transaction.timestamp >= cutoff_param,
            )
        )).all()

        for ts, tx_status, amount in window_rows:
            if ts is None:
                continue
            ts_utc = _normalize_utc(ts)
            if time_range == "24h":
                key = ts_utc.strftime("%Y-%m-%d %H:00")
            else:
                key = ts_utc.strftime("%Y-%m-%d")
            bucket = buckets.get(key)
            if bucket is None:
                continue
            if tx_status == "approved":
                bucket["approved"] += 1
            elif tx_status == "blocked":
                bucket["blocked"] += 1
            elif tx_status == "review":
                bucket["review"] += 1
            bucket["volume"] = round(bucket["volume"] + float(amount or 0.0), 2)

        daily_transactions = list(buckets.values())
        model_metrics = self._load_model_metrics()

        return {
            "total_transactions": total,
            "total_fraud": total_fraud,
            "total_approved": total_approved,
            "total_blocked": total_fraud,
            "fraud_rate": round(total_fraud / max(total, 1), 4),
            "avg_risk_score": round(float(avg_risk), 2),
            "recent_alerts": recent_alerts,
            "daily_transactions": daily_transactions,
            "risk_distribution": risk_dist,
            "model_metrics": model_metrics,
        }

    async def batch_predict(
        self,
        user: User,
        transactions: list[dict],
    ) -> dict[str, Any]:
        """Process a batch of transactions through the unified ML + SHAP pipeline."""
        predictor = self._require_predictor_or_fallback()
        history_data = await self._fetch_user_history(user.id, limit=50)

        now = datetime.now(timezone.utc)
        now_naive = now.replace(tzinfo=None)

        tx_ids: list[str] = []
        tx_rows: list[dict[str, Any]] = []
        tx_payloads: list[dict[str, Any]] = []

        for data in transactions:
            tx_id = f"TXN{uuid.uuid4().hex[:12].upper()}"
            tx_ids.append(tx_id)

            tx_rows.append({
                "user_id": user.id,
                "transaction_id": tx_id,
                "payment_type": data["payment_type"],
                "amount": data["amount"],
                "merchant_category": data["merchant_category"],
                "merchant_id": data["merchant_id"],
                "location_city": data["location_city"],
                "location_lat": data["location_lat"],
                "location_lng": data["location_lng"],
                "device_type": data["device_type"],
                "ip_address": data["ip_address"],
                "os_type": data["os_type"],
                "bank_name": data["bank_name"],
                "status": "pending",
            })

            tx_payloads.append(
                self._build_ml_payload(tx_id, user.id, data, now.isoformat())
            )

        # Run vectorized batch ML + SHAP inference off the event loop
        if predictor is not None:
            pred_results = await asyncio.to_thread(
                predictor.predict_batch, tx_payloads, history_data
            )
        else:
            pred_results = _demo_fallback_results(tx_ids)

        for tx_row, pred_res in zip(tx_rows, pred_results):
            tx_row["status"] = pred_res.prediction

        tx_res = await self.db.execute(
            insert(Transaction)
            .values(tx_rows)
            .returning(Transaction.id, Transaction.transaction_id)
        )
        tx_id_map: dict[str, int] = {row[1]: row[0] for row in tx_res.all()}

        pred_rows: list[dict[str, Any]] = []
        raw_shaps: list[Optional[dict[str, Any]]] = []
        for tx_id, pred_res in zip(tx_ids, pred_results):
            raw_shap = getattr(pred_res, "feature_contributions", None)
            if not isinstance(raw_shap, dict):
                raw_shap = None
            raw_shaps.append(raw_shap)
            pred_rows.append({
                "transaction_id": tx_id_map[tx_id],
                "anomaly_score": float(pred_res.anomaly_score),
                "is_anomaly": bool(pred_res.is_anomaly),
                "fraud_probability": float(pred_res.fraud_probability),
                "risk_score": int(pred_res.risk_score),
                "risk_level": pred_res.risk_level,
                "prediction": pred_res.prediction,
                "confidence": float(pred_res.confidence),
                "model_version": pred_res.model_version,
                "shap_explanation": raw_shap,
                "created_at": now_naive,
            })

        pred_res_db = await self.db.execute(
            insert(Prediction)
            .values(pred_rows)
            .returning(Prediction.id, Prediction.transaction_id)
        )
        pred_id_map: dict[int, int] = {row[1]: row[0] for row in pred_res_db.all()}

        risk_rows: list[dict[str, Any]] = []
        alert_rows: list[dict[str, Any]] = []
        log_rows: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        total_approved = 0
        total_blocked = 0
        total_flagged = 0
        risk_scores: list[int] = []

        for data, tx_id, pred_res, raw_shap in zip(transactions, tx_ids, pred_results, raw_shaps):
            tx_db_id = tx_id_map[tx_id]
            pred_db_id = pred_id_map[tx_db_id]
            score_int = int(pred_res.risk_score)

            risk_rows.append({
                "prediction_id": pred_db_id,
                "score": score_int,
                "risk_level": pred_res.risk_level,
                "threshold_applied": settings.FRAUD_BLOCK_THRESHOLD,
                "created_at": now_naive,
            })

            alert_dict = self._build_alert(
                user_id=user.id,
                tx_db_id=tx_db_id,
                amount=data["amount"],
                risk_score=score_int,
                risk_level=pred_res.risk_level,
                created_at=now_naive,
            )
            if alert_dict:
                alert_rows.append(alert_dict)

            log_rows.append({
                "action": "prediction",
                "user_id": user.id,
                "details": json.dumps({
                    "transaction_id": tx_id,
                    "risk_score": score_int,
                    "prediction": pred_res.prediction,
                }),
                "timestamp": now_naive,
            })

            if pred_res.prediction == "approved":
                total_approved += 1
            elif pred_res.prediction == "blocked":
                total_blocked += 1

            if pred_res.risk_level == "medium":
                total_flagged += 1

            risk_scores.append(score_int)
            shap_flat, shap_summary = _extract_shap_fields(raw_shap)

            results.append({
                "transaction_id": tx_id,
                "anomaly_score": float(pred_res.anomaly_score),
                "is_anomaly": bool(pred_res.is_anomaly),
                "fraud_probability": float(pred_res.fraud_probability),
                "risk_score": score_int,
                "risk_level": pred_res.risk_level,
                "prediction": pred_res.prediction,
                "confidence": float(pred_res.confidence),
                "model_version": pred_res.model_version,
                "shap_explanation": shap_flat,
                "shap_summary": shap_summary,
                "timestamp": now,
            })

        try:
            await self.db.execute(insert(RiskScore).values(risk_rows))
            if alert_rows:
                await self.db.execute(insert(Alert).values(alert_rows))
            await self.db.execute(insert(Log).values(log_rows))
            await self.db.commit()
        except Exception as e:
            print(f"  [WARN] Batch DB commit failed: {e}")
            await self.db.rollback()
            raise

        total = len(results)
        avg_risk = sum(risk_scores) / max(len(risk_scores), 1)
        max_risk = max(risk_scores) if risk_scores else 0
        fraud_rate = total_blocked / max(total, 1)
        flagged_rate = total_flagged / max(total, 1)

        return {
            "summary": {
                "total_analyzed": total,
                "total_approved": total_approved,
                "total_blocked": total_blocked,
                "total_flagged": total_flagged,
                "avg_risk_score": round(avg_risk, 2),
                "max_risk_score": max_risk,
                "fraud_rate": round(fraud_rate, 4),
                "flagged_rate": round(flagged_rate, 4),
            },
            "results": results,
        }

    @staticmethod
    def _load_model_metrics() -> dict:
        """Load training metrics from the ML models directory."""
        metrics_file = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "ml", "models", "training_metrics.json"
            )
        )
        try:
            with open(metrics_file) as f:
                data = json.load(f)
                return {
                    "accuracy": data.get("accuracy", 0),
                    "precision": data.get("precision", 0),
                    "recall": data.get("recall", 0),
                    "f1_score": data.get("f1_score", 0),
                    "roc_auc": data.get("roc_auc", 0),
                }
        except FileNotFoundError:
            return {"accuracy": 0, "precision": 0, "recall": 0, "f1_score": 0, "roc_auc": 0}
