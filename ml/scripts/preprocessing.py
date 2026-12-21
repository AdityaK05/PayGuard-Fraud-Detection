"""
PayGuard ML – Data Preprocessing Module (v3.0.0)
=================================================
Applies consistent category alias normalization and log1p scaling on amount
before StandardScaler + OneHotEncoder. Designed to be fit strictly on
training data inside train.py to prevent leakage.
"""

import os
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CATEGORY_ALIASES = {
    "groceries": "grocery",
    "food": "food_delivery",
    "retail": "fashion",
    "shopping": "electronics",
}


def normalize_raw_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ("payment_type", "device_type", "os_type", "bank_name", "merchant_category", "location_city"):
        if col in out.columns:
            out[col] = out[col].fillna("unknown").astype(str).str.strip().str.lower()
    if "merchant_category" in out.columns:
        out["merchant_category"] = out["merchant_category"].replace(CATEGORY_ALIASES)
    if "amount" in out.columns:
        out["amount"] = pd.to_numeric(out["amount"], errors="coerce").fillna(0.0).clip(lower=0.0)
    if "location_lat" in out.columns:
        out["location_lat"] = pd.to_numeric(out["location_lat"], errors="coerce").fillna(0.0)
    if "location_lng" in out.columns:
        out["location_lng"] = pd.to_numeric(out["location_lng"], errors="coerce").fillna(0.0)
    return out


class DataPreprocessor:
    def __init__(self):
        self.numeric_features = ["log_amount", "location_lat", "location_lng"]
        self.categorical_features = [
            "payment_type", "device_type", "os_type", "bank_name",
            "merchant_category", "location_city",
        ]
        self.preprocessor = ColumnTransformer(
            transformers=[
                ("num", StandardScaler(), self.numeric_features),
                ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), self.categorical_features),
            ],
            remainder="drop",
        )
        self.feature_names_out = None

    def _prepare(self, df: pd.DataFrame) -> pd.DataFrame:
        clean = normalize_raw_df(df)
        clean["log_amount"] = np.log1p(clean["amount"])
        return clean

    def fit(self, df: pd.DataFrame):
        prepared = self._prepare(df)
        self.preprocessor.fit(prepared)
        cat_features = self.preprocessor.named_transformers_["cat"].get_feature_names_out(
            self.categorical_features
        )
        self.feature_names_out = self.numeric_features + list(cat_features)
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        prepared = self._prepare(df)
        processed_data = self.preprocessor.transform(prepared)
        if self.feature_names_out is None:
            cat_features = self.preprocessor.named_transformers_["cat"].get_feature_names_out(
                self.categorical_features
            )
            self.feature_names_out = self.numeric_features + list(cat_features)
        return pd.DataFrame(processed_data, columns=self.feature_names_out, index=df.index)

    def fit_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        self.fit(df)
        return self.transform(df)

    def save(self, output_dir: str):
        os.makedirs(output_dir, exist_ok=True)
        joblib.dump(self, os.path.join(output_dir, "Preprocessor.pkl"))
        print(f"  > Preprocessor saved to {output_dir}")

    @classmethod
    def load(cls, input_dir: str) -> "DataPreprocessor":
        return joblib.load(os.path.join(input_dir, "Preprocessor.pkl"))


if __name__ == "__main__":
    print("DataPreprocessor is now fit strictly inside train.py to prevent data leakage.")
