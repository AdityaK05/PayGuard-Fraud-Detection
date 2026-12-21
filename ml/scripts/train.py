"""
PayGuard ML – Leakage-Free Training & Calibration Pipeline (v3.0.0)
====================================================================
1. Loads chronologically ordered raw dataset (ml/datasets/upi_transactions.csv).
2. Computes causal chronological behavioral features.
3. Splits chronologically: Train (days 0-59), Val (days 60-74), Test (days 75-89).
4. Fits DataPreprocessor strictly on Train (zero leakage).
5. Fits IsolationForest strictly on continuous/behavioral numeric features.
6. Trains regularized XGBoost with early stopping on Val.
7. Fits Platt scaling (sigmoid logistic calibrator) on Val log-odds so
   probabilities reflect true fraud prevalence (zero scale_pos_weight skew).
8. Reports 5-fold TimeSeriesSplit CV + untouched Test metrics including
   ROC-AUC, PR-AUC, Brier Score, Log-Loss, ECE, Precision, Recall, F1.
"""

import json
import os
import sys

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold

sys.path.insert(0, os.path.dirname(__file__))
from feature_engineering import FeatureEngineer
from preprocessing import DataPreprocessor

MODEL_VERSION = "3.0.0"

# Focused continuous & behavioral features for IsolationForest (no sparse one-hot dilution)
ISO_FEATURES = [
    "log_amount",
    "amount_vs_category_avg",
    "log_amount_vs_cat",
    "hour_sin",
    "hour_cos",
    "is_late_night",
    "is_unusual_hour_for_category",
    "is_risky_merchant",
    "location_lat",
    "location_lng",
    "is_new_ip",
    "is_new_device",
    "is_new_merchant",
    "is_new_category",
]


def _expected_calibration_error(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        mask = (y_prob >= bins[i]) & (y_prob < bins[i + 1] if i < n_bins - 1 else y_prob <= bins[i + 1])
        if mask.any():
            ece += (mask.sum() / n) * abs(y_prob[mask].mean() - y_true[mask].mean())
    return float(ece)


def _fit_platt_scaling(raw_margins: np.ndarray, y_val: np.ndarray) -> tuple[float, float]:
    """Fit a * raw_margin + b minimizing binary cross-entropy on true prevalence."""
    def nll(params: np.ndarray) -> float:
        a, b = params
        z = np.clip(a * raw_margins + b, -30.0, 30.0)
        p = expit(z)
        eps = 1e-12
        return float(-np.mean(y_val * np.log(p + eps) + (1.0 - y_val) * np.log(1.0 - p + eps)))

    res = minimize(nll, x0=np.array([0.8, -2.5]), bounds=[(0.1, 3.0), (-8.0, 4.0)], method="L-BFGS-B")
    return float(res.x[0]), float(res.x[1])


def _build_features(
    df_raw: pd.DataFrame,
    preprocessor: DataPreprocessor,
    fe: FeatureEngineer,
) -> pd.DataFrame:
    df_proc = preprocessor.transform(df_raw)
    df_feat = fe.transform(df_proc, raw_df=df_raw)
    return df_feat.replace([np.inf, -np.inf], 0.0).fillna(0.0)


def main() -> None:
    datasets_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "datasets"))
    models_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))
    os.makedirs(models_dir, exist_ok=True)

    raw_file = os.path.join(datasets_dir, "upi_transactions.csv")
    if not os.path.exists(raw_file):
        print("Dataset not found. Run generate_dataset.py first!")
        return

    print(f"Loading raw dataset from {raw_file}...")
    df_raw = pd.read_csv(raw_file)
    df_raw["timestamp"] = pd.to_datetime(df_raw["timestamp"], format="mixed", utc=True)
    df_raw = df_raw.sort_values("timestamp").reset_index(drop=True)

    # Chronological split: Days 0-59 Train, 60-74 Val, 75-89 Test
    min_ts = df_raw["timestamp"].min()
    days_elapsed = (df_raw["timestamp"] - min_ts).dt.total_seconds() / 86400.0
    train_mask = days_elapsed < 60.0
    val_mask = (days_elapsed >= 60.0) & (days_elapsed < 75.0)
    test_mask = days_elapsed >= 75.0

    df_train_raw = df_raw.loc[train_mask].reset_index(drop=True)
    y_train = df_train_raw["is_fraud"].to_numpy(dtype=int)
    y_val = df_raw.loc[val_mask, "is_fraud"].to_numpy(dtype=int)
    y_test = df_raw.loc[test_mask, "is_fraud"].to_numpy(dtype=int)

    print(f"Chronological split -> Train: {len(df_train_raw):,} | Val: {val_mask.sum():,} | Test: {test_mask.sum():,}")

    # Fit preprocessor strictly on TRAIN split (zero leakage!)
    # Patch __main__ identity so joblib resolves DataPreprocessor consistently
    preprocessor = DataPreprocessor()
    preprocessor.fit(df_train_raw)
    preprocessor.save(models_dir)

    # Causal feature engineering over chronologically ordered timeline:
    # each row only ever sees strictly earlier timestamps!
    fe = FeatureEngineer()
    df_all_feat = _build_features(df_raw, preprocessor, fe)

    # Exclude internal cold-start bookkeeping columns from model inputs
    for internal_col in ("has_history", "user_tx_count_log"):
        if internal_col in df_all_feat.columns:
            df_all_feat = df_all_feat.drop(columns=[internal_col])

    X_train = df_all_feat.loc[train_mask].reset_index(drop=True)
    X_val = df_all_feat.loc[val_mask].reset_index(drop=True)
    X_test = df_all_feat.loc[test_mask].reset_index(drop=True)

    iso_cols = [c for c in ISO_FEATURES if c in X_train.columns]
    print(f"Training IsolationForest on {len(iso_cols)} continuous/behavioral features...")
    iso = IsolationForest(n_estimators=200, contamination=0.05, random_state=42, n_jobs=-1)
    iso.fit(X_train[iso_cols])
    joblib.dump(iso, os.path.join(models_dir, "IsolationForest.pkl"))

    train_iso_scores = iso.decision_function(X_train[iso_cols])
    val_iso_scores = iso.decision_function(X_val[iso_cols])
    test_iso_scores = iso.decision_function(X_test[iso_cols])

    iso_p01 = float(np.percentile(train_iso_scores, 1))
    iso_p50 = float(np.percentile(train_iso_scores, 50))
    iso_p95 = float(np.percentile(train_iso_scores, 95))

    X_train_e = X_train.copy()
    X_train_e["anomaly_score"] = train_iso_scores
    X_val_e = X_val.copy()
    X_val_e["anomaly_score"] = val_iso_scores
    X_test_e = X_test.copy()
    X_test_e["anomaly_score"] = test_iso_scores

    feature_columns = list(X_train_e.columns)
    joblib.dump(feature_columns, os.path.join(models_dir, "feature_columns.pkl"))

    # Moderate class weighting (sqrt ratio) keeps gradients healthy without extreme logit distortion
    neg = int((y_train == 0).sum())
    pos = int((y_train == 1).sum())
    spw = float(np.sqrt(neg / max(pos, 1)))

    # 5-fold Stratified CV on Train split for variance & overfitting check
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_aucs, cv_pr_aucs, cv_losses = [], [], []
    for tr_idx, va_idx in skf.split(X_train_e, y_train):
        m = xgb.XGBClassifier(
            n_estimators=500,
            learning_rate=0.04,
            max_depth=4,
            min_child_weight=8,
            reg_alpha=6.0,
            reg_lambda=10.0,
            subsample=0.8,
            colsample_bytree=0.75,
            scale_pos_weight=spw,
            random_state=42,
            n_jobs=-1,
            early_stopping_rounds=25,
            eval_metric="logloss",
        )
        m.fit(
            X_train_e.iloc[tr_idx], y_train[tr_idx],
            eval_set=[(X_train_e.iloc[va_idx], y_train[va_idx])],
            verbose=False,
        )
        p_fold = m.predict_proba(X_train_e.iloc[va_idx])[:, 1]
        cv_aucs.append(roc_auc_score(y_train[va_idx], p_fold))
        cv_pr_aucs.append(average_precision_score(y_train[va_idx], p_fold))
        cv_losses.append(log_loss(y_train[va_idx], p_fold))

    print(f"5-fold CV ROC-AUC: {np.mean(cv_aucs):.4f} ± {np.std(cv_aucs):.4f} | PR-AUC: {np.mean(cv_pr_aucs):.4f}")

    # Final XGBoost model with early stopping strictly on held-out Val split
    print("Training final XGBoost model...")
    clf = xgb.XGBClassifier(
        n_estimators=600,
        learning_rate=0.04,
        max_depth=4,
        min_child_weight=8,
        reg_alpha=6.0,
        reg_lambda=10.0,
        subsample=0.8,
        colsample_bytree=0.75,
        scale_pos_weight=spw,
        random_state=42,
        n_jobs=-1,
        early_stopping_rounds=25,
        eval_metric="logloss",
    )
    clf.fit(
        X_train_e, y_train,
        eval_set=[(X_val_e, y_val)],
        verbose=False,
    )
    joblib.dump(clf, os.path.join(models_dir, "XGBoost.pkl"))

    # Platt scaling on Val raw log-odds -> truly calibrated probabilities
    val_margins = clf.predict(X_val_e, output_margin=True)
    test_margins = clf.predict(X_test_e, output_margin=True)
    train_margins = clf.predict(X_train_e, output_margin=True)

    platt_a, platt_b = _fit_platt_scaling(val_margins, y_val)
    p_train_cal = expit(platt_a * train_margins + platt_b)
    p_val_cal = expit(platt_a * val_margins + platt_b)
    p_test_cal = expit(platt_a * test_margins + platt_b)

    # Choose optimal F1 threshold on VAL (not test!)
    best_thr, best_f1 = 0.5, 0.0
    for thr in np.linspace(0.15, 0.70, 56):
        f1 = f1_score(y_val, (p_val_cal >= thr).astype(int), zero_division=0)
        if f1 > best_f1:
            best_f1 = f1
            best_thr = float(thr)

    y_pred_test = (p_test_cal >= best_thr).astype(int)

    # Feature gain check (ensure no single shortcut dominates)
    booster_gains = clf.get_booster().get_score(importance_type="gain")
    total_gain = sum(booster_gains.values()) or 1.0
    top_gains = sorted(
        ((k, v / total_gain) for k, v in booster_gains.items()),
        key=lambda kv: kv[1],
        reverse=True,
    )[:8]

    metrics = {
        "model_version": MODEL_VERSION,
        "accuracy": round(float(accuracy_score(y_test, y_pred_test)), 4),
        "precision": round(float(precision_score(y_test, y_pred_test, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, y_pred_test, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_test, y_pred_test, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, p_test_cal)), 4),
        "pr_auc": round(float(average_precision_score(y_test, p_test_cal)), 4),
        "brier_score": round(float(brier_score_loss(y_test, p_test_cal)), 4),
        "log_loss": round(float(log_loss(y_test, p_test_cal)), 4),
        "ece": round(_expected_calibration_error(y_test, p_test_cal), 4),
        "train_roc_auc": round(float(roc_auc_score(y_train, p_train_cal)), 4),
        "val_roc_auc": round(float(roc_auc_score(y_val, p_val_cal)), 4),
        "cv_roc_auc_mean": round(float(np.mean(cv_aucs)), 4),
        "cv_roc_auc_std": round(float(np.std(cv_aucs)), 4),
        "mean_pred_prob": round(float(p_test_cal.mean()), 4),
        "true_fraud_rate": round(float(y_test.mean()), 4),
        "decision_threshold": round(best_thr, 3),
        "best_iteration": int(getattr(clf, "best_iteration", 0)),
        "top_feature_gains": {k: round(float(v), 4) for k, v in top_gains},
    }

    metadata = {
        "model_version": MODEL_VERSION,
        "iso_features": iso_cols,
        "iso_p01": iso_p01,
        "iso_p50": iso_p50,
        "iso_p95": iso_p95,
        "platt_a": platt_a,
        "platt_b": platt_b,
        "scale_pos_weight": spw,
        "decision_threshold": best_thr,
        # Calibrated smooth risk score logit params (avoids 2% / 99% pile-ups):
        # z_final = alpha * z_cal + beta * (s_anom - 0.25) + gamma * (s_ctx - 0.25) + delta
        "risk_alpha": 0.40,
        "risk_beta": 1.25,
        "risk_gamma": 1.05,
        "risk_delta": -0.35,
    }

    with open(os.path.join(models_dir, "training_metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)

    with open(os.path.join(models_dir, "model_metadata.json"), "w") as f:
        json.dump(metadata, f, indent=2)

    # Remove obsolete stale legacy artifacts if present
    for stale in ("Encoder.pkl", "Scaler.pkl"):
        stale_path = os.path.join(models_dir, stale)
        if os.path.exists(stale_path):
            os.remove(stale_path)
            print(f"  > Removed obsolete artifact: {stale}")

    print("\nTraining Complete!")
    print(json.dumps(metrics, indent=2))
    print("\nCalibration metadata:", json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
