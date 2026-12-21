"""
PayGuard Backend – Transaction Schemas
========================================
Pydantic models for transaction creation, prediction results,
review decisions, and dashboard data.
"""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class TransactionCreate(BaseModel):
    """Payload for submitting a new transaction for fraud analysis."""
    payment_type: str = Field(default="p2m", max_length=50, examples=["p2p", "p2m", "bill_payment"])
    amount: float = Field(..., gt=0, le=10000000, allow_inf_nan=False, examples=[2500.0])
    merchant_category: str = Field(default="general", max_length=100, examples=["electronics", "grocery"])
    merchant_id: str = Field(default="MERCH_GENERIC", max_length=100, examples=["MER1234"])
    location_city: str = Field(default="Mumbai", max_length=100, examples=["Mumbai"])
    location_lat: float = Field(default=19.076, ge=-90, le=90, allow_inf_nan=False, examples=[19.076])
    location_lng: float = Field(default=72.877, ge=-180, le=180, allow_inf_nan=False, examples=[72.877])
    device_type: str = Field(default="android", max_length=50, examples=["android", "ios"])
    ip_address: str = Field(default="192.168.1.10", max_length=50, examples=["103.1.2.3"])
    os_type: str = Field(default="android_14", max_length=50, examples=["android_14"])
    bank_name: str = Field(default="HDFC", max_length=100, examples=["HDFC"])
    timestamp: Optional[str] = Field(default=None, max_length=64)


class BatchTransactionCreate(BaseModel):
    """Payload for submitting a batch of transactions for fraud analysis."""
    transactions: list[TransactionCreate] = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Array of transactions to analyze (max 500 per batch)",
    )


class ReviewDecisionRequest(BaseModel):
    """Payload for approving or blocking a transaction during manual review."""
    decision: Literal["approve", "block"]
    comment: Optional[str] = Field(default=None, max_length=500)


class ReviewDecisionResponse(BaseModel):
    """Response payload after submitting a review decision."""
    transaction_id: str
    status: str
    decision: str
    feedback_recorded: bool
    comment: Optional[str] = None


class PredictionResultResponse(BaseModel):
    """Response payload for a fraud prediction."""
    transaction_id: str
    anomaly_score: float
    is_anomaly: bool
    fraud_probability: float
    risk_score: int
    risk_level: str
    prediction: str  # approved | review | blocked
    confidence: float
    model_version: str
    shap_explanation: Optional[dict[str, float]] = None
    shap_summary: Optional[str] = None
    timestamp: datetime


class BatchPredictionSummary(BaseModel):
    """Summary statistics for a batch prediction run."""
    total_analyzed: int
    total_approved: int
    total_blocked: int
    total_flagged: int  # medium risk
    avg_risk_score: float
    max_risk_score: int
    fraud_rate: float
    flagged_rate: float = 0.0


class BatchPredictionResponse(BaseModel):
    """Response payload for a batch fraud prediction."""
    summary: BatchPredictionSummary
    results: list[PredictionResultResponse]


class TransactionResponse(BaseModel):
    """Transaction record with its prediction."""
    id: int
    transaction_id: str
    payment_type: str
    amount: float
    merchant_category: str
    merchant_id: str
    bank_name: str
    location_city: str
    status: str
    timestamp: datetime
    risk_score: Optional[int] = None
    risk_level: Optional[str] = None
    shap_explanation: Optional[dict[str, float]] = None
    shap_summary: Optional[str] = None

    model_config = {"from_attributes": True}


class TransactionHistoryResponse(BaseModel):
    """Paginated transaction history."""
    transactions: list[TransactionResponse]
    total: int
    page: int
    per_page: int


class DashboardStats(BaseModel):
    """Dashboard summary statistics."""
    total_transactions: int
    total_fraud: int
    total_approved: int
    total_blocked: int
    fraud_rate: float
    avg_risk_score: float
    recent_alerts: list[dict[str, Any]]
    daily_transactions: list[dict[str, Any]]
    risk_distribution: dict[str, int]
    model_metrics: dict[str, float]
