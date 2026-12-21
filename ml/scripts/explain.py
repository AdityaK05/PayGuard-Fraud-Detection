"""
PayGuard ML – Explainability Module (v3.0.0)
=============================================
Provides human-readable feature labels and fast vectorized TreeSHAP
explanations using XGBoost's native `pred_contribs=True` (bit-exact with
shap.TreeExplainer, zero extra runtime overhead).
"""

import os
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))

STATIC_LABELS = {
    "log_amount": "Transaction Amount (log)",
    "amount": "Transaction Amount",
    "amount_vs_category_avg": "Amount vs Category Avg",
    "log_amount_vs_cat": "Amount Deviation (log)",
    "is_high_amount": "High Amount (>₹50k)",
    "hour": "Hour of Day",
    "hour_sin": "Time of Day (cyclic)",
    "hour_cos": "Time of Day (cyclic)",
    "is_late_night": "Late-Night Window",
    "is_unusual_hour_for_category": "Unusual Hour for Category",
    "is_risky_merchant": "High-Risk Merchant Category",
    "location_lat": "Latitude",
    "location_lng": "Longitude",
    "has_history": "Prior History Available",
    "user_tx_count_log": "Account Activity History",
    "is_new_ip": "New IP Address",
    "is_new_device": "New Device / OS",
    "is_new_merchant": "New Merchant",
    "is_new_category": "New Merchant Category",
    "anomaly_score": "Anomaly Score (Isolation Forest)",
}

ONE_HOT_PREFIXES = {
    "payment_type_": "Payment Mode",
    "device_type_": "Device",
    "os_type_": "OS",
    "bank_name_": "Bank",
    "merchant_category_": "Category",
    "location_city_": "City",
}


def format_feature_label(col: str) -> str:
    if col in STATIC_LABELS:
        return STATIC_LABELS[col]
    for prefix, display in ONE_HOT_PREFIXES.items():
        if col.startswith(prefix):
            val = col[len(prefix):].replace("_", " ").title()
            return f"{display}: {val}"
    return col.replace("_", " ").title()


def format_shap_batch(
    xgb_model: xgb.XGBClassifier,
    X_enriched: pd.DataFrame,
    top_n: int = 8,
) -> list[dict[str, Any]]:
    """
    Compute exact vectorized TreeSHAP contributions for every row in X_enriched
    using XGBoost native pred_contribs=True (~10ms for 157 rows).
    """
    if X_enriched.empty:
        return []

    booster = xgb_model.get_booster()
    dmatrix = xgb.DMatrix(X_enriched)
    contribs = booster.predict(dmatrix, pred_contribs=True)  # shape (N, F + 1)

    feature_names = list(X_enriched.columns)
    values_matrix = X_enriched.to_numpy(dtype=float)
    sv_matrix = contribs[:, :-1]
    base_values = contribs[:, -1]

    explanations: list[dict[str, Any]] = []
    k = min(top_n, len(feature_names))

    for i in range(len(X_enriched)):
        sv_row = sv_matrix[i]
        val_row = values_matrix[i]
        # Aggregate cyclic hour_sin + hour_cos contributions cleanly into one readable entry
        grouped: dict[str, dict[str, Any]] = {}
        for j, fname in enumerate(feature_names):
            sv = float(sv_row[j])
            fv = float(val_row[j])
            label = format_feature_label(fname)
            if label in grouped:
                grouped[label]["shap_value"] += sv
            else:
                grouped[label] = {
                    "shap_value": sv,
                    "feature_value": fv,
                }

        sorted_items = sorted(
            grouped.items(),
            key=lambda kv: abs(kv[1]["shap_value"]),
            reverse=True,
        )[:k]

        top_features: dict[str, dict[str, Any]] = {}
        all_shap_values: dict[str, float] = {}
        drivers: list[str] = []

        for label, meta in sorted_items:
            sv_rounded = round(float(meta["shap_value"]), 4)
            fv_rounded = round(float(meta["feature_value"]), 4)
            impact = "increases risk" if sv_rounded > 0 else "reduces risk"
            top_features[label] = {
                "shap_value": sv_rounded,
                "feature_value": fv_rounded,
                "impact": impact,
            }
            all_shap_values[label] = sv_rounded
            if len(drivers) < 3 and abs(sv_rounded) >= 0.05:
                drivers.append(f"{label} ({'+' if sv_rounded > 0 else ''}{sv_rounded:.2f})")

        summary = (
            "Top risk drivers: " + ", ".join(drivers)
            if drivers
            else "No dominant risk anomaly detected."
        )

        explanations.append({
            "base_value": round(float(base_values[i]), 4),
            "top_features": top_features,
            "all_shap_values": all_shap_values,
            "prediction_explanation": summary,
        })

    return explanations


class SHAPExplainer:
    """Backwards-compatible wrapper for single/batch SHAP explanations."""

    def __init__(self, xgb_model: xgb.XGBClassifier, feature_columns: list[str]):
        self.xgb_model = xgb_model
        self.feature_columns = feature_columns

    @classmethod
    def load(cls, models_dir: Optional[str] = None) -> "SHAPExplainer":
        load_dir = models_dir or MODELS_DIR
        xgb_model = joblib.load(os.path.join(load_dir, "XGBoost.pkl"))
        feature_columns = joblib.load(os.path.join(load_dir, "feature_columns.pkl"))
        return cls(xgb_model, feature_columns)

    def explain_prediction(self, X: pd.DataFrame, top_n: int = 8) -> dict[str, Any]:
        X_aligned = X.reindex(columns=self.feature_columns, fill_value=0.0)
        return format_shap_batch(self.xgb_model, X_aligned, top_n=top_n)[0]

    def explain_batch(self, X: pd.DataFrame, top_n: int = 8) -> list[dict[str, Any]]:
        X_aligned = X.reindex(columns=self.feature_columns, fill_value=0.0)
        return format_shap_batch(self.xgb_model, X_aligned, top_n=top_n)
