"""
PayGuard ML – Real-Time & Batch Prediction Module (v3.0.0)
===========================================================
Uses:
  - Chronological causal feature engineering
  - Continuous-feature IsolationForest anomaly detection
  - Regularized XGBoost + Platt-calibrated log-odds
  - Smooth, strictly monotonic risk calibration (0–100, no cliffs or 99% pile-up)
  - Vectorized native TreeSHAP explanations for EVERY transaction
"""

import json
import math
import os
import sys
from dataclasses import dataclass
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from scipy.special import expit

sys.path.insert(0, os.path.dirname(__file__))
from explain import format_shap_batch
from feature_engineering import FeatureEngineer
from preprocessing import DataPreprocessor

MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))
DEFAULT_BLOCK_THRESHOLD = 50
REVIEW_THRESHOLD = 25


@dataclass
class PredictionResult:
    transaction_id: str
    anomaly_score: float
    is_anomaly: bool
    fraud_probability: float
    risk_score: int
    risk_level: str
    prediction: str
    confidence: float
    model_version: str
    feature_contributions: Optional[dict[str, Any]] = None


class FraudPredictor:
    def __init__(
        self,
        preprocessor: DataPreprocessor,
        feature_engineer: FeatureEngineer,
        iso_model: Any,
        xgb_model: Any,
        feature_columns: list[str],
        metadata: Optional[dict[str, Any]] = None,
        model_version: str = "3.0.0",
        block_threshold: int = DEFAULT_BLOCK_THRESHOLD,
    ):
        self.preprocessor = preprocessor
        self.feature_engineer = feature_engineer
        self.iso_model = iso_model
        self.xgb_model = xgb_model
        self.feature_columns = feature_columns
        self.metadata = metadata or {}
        self.model_version = self.metadata.get("model_version", model_version)
        self.block_threshold = int(block_threshold)

        self.iso_features = self.metadata.get(
            "iso_features",
            [c for c in self.feature_columns if c != "anomaly_score"],
        )
        self.iso_p01 = float(self.metadata.get("iso_p01", -0.08))
        self.iso_p95 = float(self.metadata.get("iso_p95", 0.12))
        self.platt_a = float(self.metadata.get("platt_a", 1.0))
        self.platt_b = float(
            self.metadata.get(
                "platt_b",
                -math.log(max(float(self.metadata.get("scale_pos_weight", 1.0)), 1.0)),
            )
        )
        self.risk_alpha = float(self.metadata.get("risk_alpha", 0.40))
        self.risk_beta = float(self.metadata.get("risk_beta", 1.25))
        self.risk_gamma = float(self.metadata.get("risk_gamma", 1.05))
        self.risk_delta = float(self.metadata.get("risk_delta", -0.35))

    @classmethod
    def load(
        cls,
        models_dir: Optional[str] = None,
        block_threshold: int = DEFAULT_BLOCK_THRESHOLD,
    ) -> "FraudPredictor":
        load_dir = models_dir or MODELS_DIR
        preprocessor = DataPreprocessor.load(load_dir)
        feature_engineer = FeatureEngineer()
        iso_model = joblib.load(os.path.join(load_dir, "IsolationForest.pkl"))
        xgb_model = joblib.load(os.path.join(load_dir, "XGBoost.pkl"))
        feature_columns = joblib.load(os.path.join(load_dir, "feature_columns.pkl"))

        meta_path = os.path.join(load_dir, "model_metadata.json")
        metadata = {}
        if os.path.exists(meta_path):
            with open(meta_path) as f:
                metadata = json.load(f)

        return cls(
            preprocessor=preprocessor,
            feature_engineer=feature_engineer,
            iso_model=iso_model,
            xgb_model=xgb_model,
            feature_columns=feature_columns,
            metadata=metadata,
            block_threshold=block_threshold,
        )

    def _compute_result(
        self,
        transaction: dict,
        anomaly_score: float,
        is_anomaly: bool,
        raw_margin: float,
        cat_ratio: float,
        is_late: int,
        shap_dict: Optional[dict[str, Any]],
    ) -> PredictionResult:
        tx_id = str(transaction.get("transaction_id", "UNKNOWN"))

        # 1. Platt-calibrated true fraud probability and log-odds
        z_cal = float(np.clip(self.platt_a * raw_margin + self.platt_b, -20.0, 20.0))
        fraud_probability = float(expit(z_cal))
        confidence = float(max(fraud_probability, 1.0 - fraud_probability))

        # 2. Smooth continuous IsolationForest anomaly severity in [0, 1]
        denom = max(self.iso_p95 - self.iso_p01, 1e-6)
        raw_anom = (self.iso_p95 - anomaly_score) / denom
        if raw_anom <= 0.0:
            s_anom = 0.0
        elif raw_anom <= 1.0:
            s_anom = raw_anom * 0.85
        else:
            # Smooth asymptotic approach to 1.0 for extreme outliers
            s_anom = 0.85 + 0.15 * math.tanh(raw_anom - 1.0)

        # 3. Smooth bounded contextual signals in [0, 1] (zero cliff jumps)
        amt = max(10.0, float(transaction.get("amount", 500) or 500))
        s_amt = min(1.0, max(0.0, (math.log10(amt) - 2.0) / 3.5))
        s_cat = min(1.0, max(0.0, math.log2(max(1.0, cat_ratio)) / 4.0))

        city_str = str(transaction.get("location_city", "")).lower()
        is_foreign = any(tok in city_str for tok in ("dubai", "foreign", "international", "geneva", "moscow", "russia"))
        geo_val = 1.0 if is_foreign else 0.0

        s_ctx = 0.35 * s_amt + 0.35 * s_cat + 0.15 * float(is_late) + 0.15 * geo_val

        # 4. Strictly monotonic, cliff-free log-odds fusion -> smooth 2..99 score
        z_final = (
            self.risk_alpha * z_cal
            + self.risk_beta * (s_anom - 0.25)
            + self.risk_gamma * (s_ctx - 0.25)
            + self.risk_delta
        )
        score_float = 2.0 + 97.0 * float(expit(z_final))
        risk_score = int(round(min(99.0, max(2.0, score_float))))

        # Unified threshold-driven decision (matches RiskScore.threshold_applied)
        if risk_score >= self.block_threshold:
            risk_level = "fraud"
            prediction = "blocked"
        elif risk_score >= REVIEW_THRESHOLD:
            risk_level = "medium"
            prediction = "review"
        else:
            risk_level = "safe"
            prediction = "approved"

        return PredictionResult(
            transaction_id=tx_id,
            anomaly_score=float(anomaly_score),
            is_anomaly=bool(is_anomaly),
            fraud_probability=round(fraud_probability, 6),
            risk_score=risk_score,
            risk_level=risk_level,
            prediction=prediction,
            confidence=round(confidence, 6),
            model_version=self.model_version,
            feature_contributions=shap_dict,
        )

    def predict_batch(
        self,
        transactions: list[dict],
        history: Optional[list[dict]] = None,
        compute_shap: bool = True,
    ) -> list[PredictionResult]:
        if not transactions:
            return []

        df_current = pd.DataFrame(transactions)
        hist_len = len(history) if history else 0

        if hist_len > 0:
            df_hist = pd.DataFrame(history)
            df_raw = pd.concat([df_hist, df_current], ignore_index=True)
        else:
            df_raw = df_current

        df_processed_all = self.preprocessor.transform(df_raw)
        df_features_all = self.feature_engineer.transform(df_processed_all, raw_df=df_raw)

        df_slice = df_features_all.iloc[hist_len:]
        X_base = df_slice.reindex(columns=[c for c in self.feature_columns if c != "anomaly_score"], fill_value=0.0)

        X_iso = X_base.reindex(columns=self.iso_features, fill_value=0.0)
        anomaly_scores = self.iso_model.decision_function(X_iso)
        is_anomalies = self.iso_model.predict(X_iso) == -1

        X_enriched = X_base.copy()
        X_enriched["anomaly_score"] = anomaly_scores
        X_enriched = X_enriched.reindex(columns=self.feature_columns, fill_value=0.0)

        raw_margins = self.xgb_model.predict(X_enriched, output_margin=True)

        if compute_shap:
            shap_list = format_shap_batch(self.xgb_model, X_enriched, top_n=8)
        else:
            shap_list = [None] * len(transactions)

        cat_ratios = (
            df_slice["amount_vs_category_avg"].to_numpy(dtype=float)
            if "amount_vs_category_avg" in df_slice.columns
            else np.ones(len(transactions))
        )
        is_lates = (
            df_slice["is_late_night"].to_numpy(dtype=int)
            if "is_late_night" in df_slice.columns
            else np.zeros(len(transactions), dtype=int)
        )

        results: list[PredictionResult] = []
        for i, tx in enumerate(transactions):
            results.append(
                self._compute_result(
                    transaction=tx,
                    anomaly_score=float(anomaly_scores[i]),
                    is_anomaly=bool(is_anomalies[i]),
                    raw_margin=float(raw_margins[i]),
                    cat_ratio=float(cat_ratios[i]),
                    is_late=int(is_lates[i]),
                    shap_dict=shap_list[i],
                )
            )
        return results

    def predict(
        self,
        transaction: dict,
        history: Optional[list[dict]] = None,
        compute_shap: bool = True,
    ) -> PredictionResult:
        return self.predict_batch([transaction], history=history, compute_shap=compute_shap)[0]
