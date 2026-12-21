"""
PayGuard Backend – Admin Router
=================================
API endpoints for admin operations: analytics, user management,
model performance, retraining, and dataset upload.
"""

import csv
import io
import json
import os
import re
import tempfile
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.database import get_db
from src.core.dependencies import require_admin
from src.core.models import Log, Prediction, Transaction, User

router = APIRouter(prefix="/admin", tags=["Admin"])

MAX_DATASET_BYTES = 10 * 1024 * 1024  # 10 MB
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MB

# Simple in-memory cache for XGBoost feature importances keyed by file mtime
_feature_importance_cache: dict[str, Any] = {
    "mtime": None,
    "values": {},
}


def _load_feature_importances() -> dict[str, float]:
    """Load and cache XGBoost feature importances in memory."""
    models_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "models")
    )
    xgb_path = os.path.join(models_dir, "XGBoost.pkl")
    cols_path = os.path.join(models_dir, "feature_columns.pkl")

    try:
        mtime = os.path.getmtime(xgb_path)
        if _feature_importance_cache["mtime"] == mtime:
            return _feature_importance_cache["values"]

        import joblib

        xgb = joblib.load(xgb_path)
        columns = joblib.load(cols_path)
        importances = xgb.feature_importances_
        result = {
            col: round(float(importances[i]), 4)
            for i, col in enumerate(columns)
        }
        _feature_importance_cache["mtime"] = mtime
        _feature_importance_cache["values"] = result
        return result
    except Exception:
        return {}


# ── Response Models ──────────────────────────────────────────────

class AdminStats(BaseModel):
    total_users: int
    total_transactions: int
    total_fraud: int
    total_blocked: int
    fraud_rate: float
    avg_risk_score: float
    active_users: int
    model_version: str
    risk_distribution: dict[str, int]
    recent_fraud: list[dict[str, Any]]


class UserItem(BaseModel):
    id: int
    email: str
    name: str
    role: str
    is_active: bool
    transaction_count: int

    model_config = {"from_attributes": True}


class ModelPerformance(BaseModel):
    accuracy: float
    precision: float
    recall: float
    f1_score: float
    roc_auc: float
    model_version: str
    confusion_matrix: list[list[int]]
    feature_importance: dict[str, float]


# ── Endpoints ────────────────────────────────────────────────────

@router.get(
    "/stats",
    response_model=AdminStats,
    summary="Get system-wide analytics",
)
async def get_admin_stats(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Get aggregate statistics across all users and transactions."""
    user_count = (await db.execute(
        select(func.count()).select_from(User)
    )).scalar() or 0

    active_users = (await db.execute(
        select(func.count()).select_from(User).where(User.is_active == True)  # noqa: E712
    )).scalar() or 0

    tx_count = (await db.execute(
        select(func.count()).select_from(Transaction)
    )).scalar() or 0

    fraud_count = (await db.execute(
        select(func.count()).select_from(Transaction).where(
            Transaction.status == "blocked"
        )
    )).scalar() or 0

    avg_risk = (await db.execute(
        select(func.avg(Prediction.risk_score))
    )).scalar() or 0.0

    risk_dist = {"safe": 0, "medium": 0, "fraud": 0}
    dist_result = await db.execute(
        select(Prediction.risk_level, func.count()).group_by(Prediction.risk_level)
    )
    for level, count in dist_result.all():
        if level in risk_dist:
            risk_dist[level] = count

    # Eager-load prediction to prevent async MissingGreenlet 500 error
    recent_result = await db.execute(
        select(Transaction)
        .options(selectinload(Transaction.prediction))
        .where(Transaction.status == "blocked")
        .order_by(Transaction.timestamp.desc())
        .limit(10)
    )
    recent_fraud = [
        {
            "transaction_id": tx.transaction_id,
            "amount": tx.amount,
            "merchant_category": tx.merchant_category,
            "timestamp": tx.timestamp.isoformat() if tx.timestamp else None,
            "risk_score": tx.prediction.risk_score if tx.prediction else None,
        }
        for tx in recent_result.scalars().all()
    ]

    metrics_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "models", "training_metrics.json")
    )
    model_version = "N/A"
    try:
        with open(metrics_path) as f:
            model_version = json.load(f).get("model_version", "N/A")
    except FileNotFoundError:
        pass

    return AdminStats(
        total_users=user_count,
        total_transactions=tx_count,
        total_fraud=fraud_count,
        total_blocked=fraud_count,
        fraud_rate=round(fraud_count / max(tx_count, 1), 4),
        avg_risk_score=round(float(avg_risk), 2),
        active_users=active_users,
        model_version=model_version,
        risk_distribution=risk_dist,
        recent_fraud=recent_fraud,
    )


@router.get(
    "/users",
    response_model=list[UserItem],
    summary="List all users",
)
async def list_users(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
):
    """Get a paginated list of registered users with their transaction counts (single query)."""
    offset = (page - 1) * per_page

    stmt = (
        select(
            User.id,
            User.email,
            User.name,
            User.role,
            User.is_active,
            func.count(Transaction.id).label("transaction_count"),
        )
        .outerjoin(Transaction, Transaction.user_id == User.id)
        .group_by(User.id)
        .order_by(User.created_at.desc())
        .offset(offset)
        .limit(per_page)
    )
    rows = (await db.execute(stmt)).all()

    return [
        UserItem(
            id=row.id,
            email=row.email,
            name=row.name,
            role=row.role,
            is_active=row.is_active,
            transaction_count=int(row.transaction_count or 0),
        )
        for row in rows
    ]


@router.get(
    "/model/performance",
    response_model=ModelPerformance,
    summary="Get ML model performance metrics",
)
async def get_model_performance(
    admin: Annotated[User, Depends(require_admin)],
):
    """Return the trained model's evaluation metrics with cached feature importances."""
    metrics_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "models", "training_metrics.json")
    )

    try:
        with open(metrics_path) as f:
            data = json.load(f)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Model metrics not found. Train the model first.",
        )

    feature_importance = _load_feature_importances()

    return ModelPerformance(
        accuracy=data.get("accuracy", 0),
        precision=data.get("precision", 0),
        recall=data.get("recall", 0),
        f1_score=data.get("f1_score", 0),
        roc_auc=data.get("roc_auc", 0),
        model_version=data.get("model_version", "N/A"),
        confusion_matrix=data.get("confusion_matrix", [[0, 0], [0, 0]]),
        feature_importance=feature_importance,
    )


@router.post(
    "/retrain",
    summary="Trigger model retraining",
)
async def retrain_model(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Trigger a model retrain using the latest dataset.
    In production, this would queue a background job.
    """
    log = Log(
        action="model_retrain",
        user_id=admin.id,
        details="Model retrain triggered by admin",
    )
    db.add(log)

    return {
        "status": "queued",
        "message": "Model retraining has been queued. This may take several minutes.",
    }


@router.post(
    "/upload-dataset",
    summary="Upload a new training dataset",
)
async def upload_dataset(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    file: UploadFile = File(...),
):
    """Upload a validated CSV dataset (max 10 MB) for model training."""
    raw_name = os.path.basename(file.filename or "")
    sanitized_name = re.sub(r"[^a-zA-Z0-9._-]", "_", raw_name)
    _, ext = os.path.splitext(sanitized_name)

    if not sanitized_name or ext.lower() != ".csv":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV files are accepted",
        )

    datasets_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml", "datasets")
    )
    os.makedirs(datasets_dir, exist_ok=True)
    target_path = os.path.join(datasets_dir, "uploaded_dataset.csv")

    tmp_path = None
    total_bytes = 0
    header_checked = False

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=datasets_dir,
            prefix=".upload_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name

            while True:
                chunk = await file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > MAX_DATASET_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="Dataset exceeds maximum allowed size of 10 MB",
                    )

                if not header_checked:
                    try:
                        first_line = chunk.decode("utf-8-sig", errors="strict").splitlines()[0]
                        headers = next(csv.reader(io.StringIO(first_line)), [])
                    except Exception:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Uploaded file is not a valid UTF-8 CSV",
                        )

                    if not headers or not any(h.strip() for h in headers):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="CSV file is missing valid header columns",
                        )
                    header_checked = True

                tmp_file.write(chunk)

        if total_bytes == 0 or not header_checked:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded CSV file is empty",
            )

        os.replace(tmp_path, target_path)
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    log = Log(
        action="dataset_upload",
        user_id=admin.id,
        details=f"Uploaded dataset: {sanitized_name} ({total_bytes} bytes)",
    )
    db.add(log)

    return {
        "status": "uploaded",
        "filename": sanitized_name,
        "size_bytes": total_bytes,
        "message": "Dataset uploaded successfully. Trigger /admin/retrain to use it.",
    }
