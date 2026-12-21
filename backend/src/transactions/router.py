"""
PayGuard Backend – Transactions Router
========================================
API endpoints for transaction submission, review, history, and dashboard.
"""

from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.dependencies import get_current_user
from src.core.models import User
from src.core.security import limiter
from src.transactions.schemas import (
    BatchPredictionResponse,
    BatchTransactionCreate,
    DashboardStats,
    PredictionResultResponse,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    TransactionCreate,
    TransactionHistoryResponse,
)
from src.transactions.service import TransactionService

router = APIRouter(tags=["Transactions"])


@router.post(
    "/predict",
    response_model=PredictionResultResponse,
    summary="Submit transaction for fraud prediction",
)
@limiter.limit("60/minute")
async def predict_transaction(
    request: Request,
    body: TransactionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Submit a UPI transaction for real-time fraud analysis.

    Pipeline: Preprocess → Feature Engineer → Isolation Forest →
    XGBoost → Risk Score → SHAP Explanation → Decision Engine → Response
    """
    service = TransactionService(db)
    result = await service.create_and_predict(
        user=current_user,
        data=body.model_dump(),
    )
    return PredictionResultResponse(**result)


@router.post(
    "/predict/batch",
    response_model=BatchPredictionResponse,
    summary="Submit a batch of transactions for fraud prediction",
)
@limiter.limit("10/minute")
async def predict_batch(
    request: Request,
    body: BatchTransactionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Submit up to 500 transactions for vectorized batch fraud analysis.
    """
    service = TransactionService(db)
    tx_dicts = [tx.model_dump() for tx in body.transactions]
    result = await service.batch_predict(user=current_user, transactions=tx_dicts)
    return BatchPredictionResponse(**result)


@router.get(
    "/transactions",
    response_model=TransactionHistoryResponse,
    summary="Get transaction history",
)
async def get_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=100),
    status: Optional[str] = Query(None, pattern="^(approved|review|blocked|pending)$"),
):
    """Get paginated, optionally filtered transaction history for the authenticated user."""
    service = TransactionService(db)
    return await service.get_user_transactions(
        user_id=current_user.id,
        page=page,
        per_page=per_page,
        search=search,
        status_filter=status,
    )


@router.get(
    "/history",
    response_model=TransactionHistoryResponse,
    summary="Get transaction history (alias)",
)
async def get_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=100),
    status: Optional[str] = Query(None, pattern="^(approved|review|blocked|pending)$"),
):
    """Alias for /transactions endpoint."""
    service = TransactionService(db)
    return await service.get_user_transactions(
        user_id=current_user.id,
        page=page,
        per_page=per_page,
        search=search,
        status_filter=status,
    )


@router.patch(
    "/transactions/{transaction_id}/review",
    response_model=ReviewDecisionResponse,
    summary="Approve or block a transaction during review",
)
async def review_transaction(
    transaction_id: str,
    body: ReviewDecisionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update a transaction's status (`approved` or `blocked`) and record feedback.
    Users may review their own transactions; analysts and admins may review any.
    """
    service = TransactionService(db)
    result = await service.review_transaction(
        user=current_user,
        transaction_id=transaction_id,
        decision=body.decision,
        comment=body.comment,
    )
    return ReviewDecisionResponse(**result)


@router.get(
    "/dashboard",
    response_model=DashboardStats,
    summary="Get dashboard statistics",
)
async def get_dashboard(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    time_range: str = Query("7d", alias="range", pattern="^(24h|7d|30d)$"),
):
    """Get dashboard summary statistics and time-bucketed activity for the authenticated user."""
    service = TransactionService(db)
    return await service.get_dashboard_stats(
        user_id=current_user.id,
        time_range=time_range,
    )
