"""
PayGuard ML – Feature Engineering Module (v3.0.0)
==================================================
Computes temporal (including cyclic sin/cos), monetary deviation, category
risk, and strictly chronological per-user behavioral context features.
"""

from typing import Optional

import numpy as np
import pandas as pd

from preprocessing import CATEGORY_ALIASES

CATEGORY_LIMITS = {
    "grocery": (1500, 12000),
    "food_delivery": (500, 3500),
    "entertainment": (1000, 6000),
    "utilities": (2000, 15000),
    "fuel": (2000, 10000),
    "fashion": (3000, 22000),
    "electronics": (15000, 100000),
    "travel": (10000, 80000),
    "healthcare": (5000, 50000),
    "education": (20000, 150000),
    "jewellery": (30000, 300000),
    "real_estate": (50000, 500000),
    "insurance": (10000, 50000),
    "gaming": (1000, 12000),
    "charity": (1000, 10000),
    "crypto": (40000, 400000),
    "betting": (5000, 45000),
}

PHYSICAL_CATEGORIES = {"grocery", "fashion", "electronics", "jewellery", "fuel"}
RISKY_CATEGORIES = {"jewellery", "real_estate", "gaming", "crypto", "betting"}


def _normalize_cat_series(series: pd.Series) -> pd.Series:
    return series.fillna("unknown").astype(str).str.strip().str.lower().replace(CATEGORY_ALIASES)


class FeatureEngineer:
    def __init__(self):
        pass

    def transform(self, df: pd.DataFrame, raw_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        df = df.copy()
        ref = raw_df.copy() if raw_df is not None else df.copy()

        # ── Temporal signals ───────────────────────────────────────
        if "timestamp" in ref.columns:
            timestamps = pd.to_datetime(ref["timestamp"], format="mixed", utc=True, errors="coerce")
            hours = timestamps.dt.hour.fillna(12).astype(int)
        else:
            timestamps = pd.Series(pd.NaT, index=ref.index)
            hours = pd.Series(12, index=ref.index)

        df["hour"] = hours
        df["hour_sin"] = np.sin(2 * np.pi * hours / 24.0)
        df["hour_cos"] = np.cos(2 * np.pi * hours / 24.0)
        df["is_late_night"] = ((hours >= 23) | (hours <= 4)).astype(int)

        # ── Category normalization & monetary ratios ───────────────
        if "merchant_category" in ref.columns:
            norm_cat = _normalize_cat_series(ref["merchant_category"])
        else:
            norm_cat = pd.Series("unknown", index=ref.index)

        if "amount" in ref.columns:
            amounts = pd.to_numeric(ref["amount"], errors="coerce").fillna(0.0).clip(lower=0.0)
            df["is_high_amount"] = (amounts > 50000).astype(int)
            cat_means = norm_cat.map(lambda c: CATEGORY_LIMITS.get(c, (2000, 20000))[0]).astype(float)
            df["amount_vs_category_avg"] = (amounts / cat_means.clip(lower=1.0)).clip(upper=200.0)
            df["log_amount_vs_cat"] = np.log1p(df["amount_vs_category_avg"])
        else:
            df["is_high_amount"] = 0
            df["amount_vs_category_avg"] = 0.0
            df["log_amount_vs_cat"] = 0.0

        df["is_unusual_hour_for_category"] = (
            norm_cat.isin(PHYSICAL_CATEGORIES) & df["is_late_night"].astype(bool)
        ).astype(int)
        df["is_risky_merchant"] = norm_cat.isin(RISKY_CATEGORIES).astype(int)

        # ── Chronological behavioral context per user ──────────────
        if "user_id" in ref.columns:
            ref_work = ref.copy()
            ref_work["_norm_cat"] = norm_cat
            ref_work["_ts"] = timestamps
            ref_work["_orig_idx"] = np.arange(len(ref_work))

            # Sort strictly by (user_id, timestamp, original order) for causal cumcounts
            ref_sorted = ref_work.sort_values(["user_id", "_ts", "_orig_idx"], kind="mergesort")
            prior_tx_count = ref_sorted.groupby("user_id").cumcount()
            ref_sorted["_has_history"] = (prior_tx_count > 0).astype(int)
            ref_sorted["_history_log"] = np.log1p(prior_tx_count)

            if "ip_address" in ref_sorted.columns:
                ip_clean = ref_sorted["ip_address"].fillna("unknown").astype(str).str.strip().str.lower()
                cum_ip = ref_sorted.assign(_ip=ip_clean).groupby(["user_id", "_ip"]).cumcount()
                ref_sorted["_is_new_ip"] = ((cum_ip == 0) & (prior_tx_count > 0)).astype(int)
            else:
                ref_sorted["_is_new_ip"] = 0

            if "device_type" in ref_sorted.columns and "os_type" in ref_sorted.columns:
                sig = (
                    ref_sorted["device_type"].fillna("unknown").astype(str).str.strip().str.lower()
                    + "_"
                    + ref_sorted["os_type"].fillna("unknown").astype(str).str.strip().str.lower()
                )
                cum_dev = ref_sorted.assign(_sig=sig).groupby(["user_id", "_sig"]).cumcount()
                ref_sorted["_is_new_device"] = ((cum_dev == 0) & (prior_tx_count > 0)).astype(int)
            else:
                ref_sorted["_is_new_device"] = 0

            if "merchant_id" in ref_sorted.columns:
                merch_clean = ref_sorted["merchant_id"].fillna("unknown").astype(str).str.strip().str.lower()
                cum_merch = ref_sorted.assign(_m=merch_clean).groupby(["user_id", "_m"]).cumcount()
                ref_sorted["_is_new_merchant"] = ((cum_merch == 0) & (prior_tx_count > 0)).astype(int)
            else:
                ref_sorted["_is_new_merchant"] = 0

            cum_cat = ref_sorted.groupby(["user_id", "_norm_cat"]).cumcount()
            ref_sorted["_is_new_category"] = ((cum_cat == 0) & (prior_tx_count > 0)).astype(int)

            # Realign back to original DataFrame row order
            restored = ref_sorted.sort_values("_orig_idx", kind="mergesort")
            df["has_history"] = restored["_has_history"].to_numpy()
            df["user_tx_count_log"] = restored["_history_log"].to_numpy()
            df["is_new_ip"] = restored["_is_new_ip"].to_numpy()
            df["is_new_device"] = restored["_is_new_device"].to_numpy()
            df["is_new_merchant"] = restored["_is_new_merchant"].to_numpy()
            df["is_new_category"] = restored["_is_new_category"].to_numpy()
        else:
            # Cold-start without user_id: neutral flags instead of falsely flagging everything as compromised
            df["has_history"] = 0
            df["user_tx_count_log"] = 0.0
            df["is_new_ip"] = 0
            df["is_new_device"] = 0
            df["is_new_merchant"] = 0
            df["is_new_category"] = 0

        df = df.replace([np.inf, -np.inf], 0.0).fillna(0.0)
        return df


if __name__ == "__main__":
    print("FeatureEngineer runs inside train.py / predict.py with chronological causal state.")
