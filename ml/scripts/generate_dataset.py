"""
PayGuard – Synthetic UPI Transaction Dataset Generator (v3.0.0)
================================================================
Generates a realistic, chronologically ordered synthetic dataset of UPI
transactions with minimal brittle shortcuts so models generalize smoothly
instead of memorizing artificial artifacts.

Output: ml/datasets/upi_transactions.csv (20,000 rows, ~5% fraud rate, 90 days)
"""

import os
import random
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

SEED = 42
NUM_TRANSACTIONS = 20_000
FRAUD_RATE = 0.05
NUM_USERS = 500
NUM_DAYS = 90
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "datasets")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "upi_transactions.csv")

MERCHANT_CATEGORIES = [
    "grocery", "electronics", "food_delivery", "travel", "fuel",
    "entertainment", "utilities", "healthcare", "education", "fashion",
    "jewellery", "real_estate", "insurance", "gaming", "charity", "crypto", "betting",
]

# Weighted slightly higher for common fraud vectors while keeping ALL 17 categories represented
FRAUD_CATEGORY_WEIGHTS = [
    0.05, 0.11, 0.04, 0.08, 0.02,
    0.05, 0.03, 0.02, 0.02, 0.05,
    0.10, 0.08, 0.02, 0.08, 0.03, 0.12, 0.10,
]

# (Mean, Max) for normal legitimate transactions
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

PAYMENT_TYPES = ["p2p", "p2m", "bill_payment", "recharge", "subscription"]
DEVICE_TYPES = ["android", "ios", "web", "feature_phone"]
OS_TYPES = ["android_13", "android_14", "ios_17", "ios_18", "windows", "linux"]
BANK_NAMES = [
    "SBI", "HDFC", "ICICI", "Axis", "Kotak", "PNB",
    "BOB", "Canara", "IndusInd", "Yes_Bank", "Federal", "IDBI",
]
CITIES = [
    ("Mumbai", 19.076, 72.877),
    ("Delhi", 28.644, 77.216),
    ("Bangalore", 12.971, 77.594),
    ("Hyderabad", 17.385, 78.486),
    ("Chennai", 13.082, 80.270),
    ("Kolkata", 22.572, 88.363),
    ("Pune", 18.520, 73.856),
    ("Ahmedabad", 23.022, 72.571),
    ("Jaipur", 26.912, 75.787),
    ("Lucknow", 26.846, 80.946),
]


def _generate_upi_id(user_idx: int) -> str:
    prefixes = ["user", "pay", "txn", "upi"]
    banks = ["oksbi", "okaxis", "okicici", "okhdfcbank", "ybl", "paytm", "apl"]
    return f"{random.choice(prefixes)}{user_idx:04d}@{random.choice(banks)}"


def _generate_ip(rng: random.Random | None = None) -> str:
    r = rng or random
    first_octet = r.choice([103, 106, 117, 122, 157, 182, 203])
    return f"{first_octet}.{r.randint(0, 255)}.{r.randint(0, 255)}.{r.randint(1, 254)}"


def _build_user_profiles(num_users: int) -> dict[int, dict]:
    profiles: dict[int, dict] = {}
    for uid in range(1, num_users + 1):
        rng = random.Random(10_000 + uid)
        home_city, home_lat, home_lng = rng.choice(CITIES)
        # Assign realistic mix of mobile, web, and occasional linux/feature_phone users
        device = rng.choices(DEVICE_TYPES, weights=[0.46, 0.34, 0.16, 0.04])[0]
        if device == "android":
            os_type = rng.choice(["android_13", "android_14"])
        elif device == "ios":
            os_type = rng.choice(["ios_17", "ios_18"])
        elif device == "web":
            os_type = rng.choices(["windows", "linux", "ios_17", "android_14"], weights=[0.55, 0.25, 0.10, 0.10])[0]
        else:
            os_type = rng.choice(["android_13", "linux"])

        fav_merchants = [f"MER{uid:03d}_{m:02d}" for m in range(rng.randint(8, 14))]
        fav_categories = rng.sample(MERCHANT_CATEGORIES, k=rng.randint(4, 7))
        profiles[uid] = {
            "home_city": home_city,
            "home_lat": home_lat,
            "home_lng": home_lng,
            "ip": _generate_ip(rng),
            "device": device,
            "os": os_type,
            "bank": rng.choice(BANK_NAMES),
            "upi_id": f"user{uid:04d}@{rng.choice(['oksbi', 'okaxis', 'okicici', 'okhdfcbank', 'ybl'])}",
            "fav_merchants": fav_merchants,
            "fav_categories": fav_categories,
        }
    return profiles


def _generate_legitimate_transaction(
    tx_id: int,
    user_idx: int,
    profile: dict,
    timestamp: datetime,
) -> dict:
    # 75% favorite category, 25% exploring another category
    if random.random() < 0.75:
        category = random.choice(profile["fav_categories"])
    else:
        category = random.choice(MERCHANT_CATEGORIES)

    mean_val, max_val = CATEGORY_LIMITS[category]

    # ~25% realistic everyday small Indian UPI payments (Rs 5 - Rs 500)
    if random.random() < 0.25 and category not in ("real_estate", "jewellery", "crypto"):
        amount = round(random.uniform(5.0, 500.0), 2)
    else:
        mu = np.log(mean_val) - 0.5
        amount = round(float(np.random.lognormal(mean=mu, sigma=0.95)), 2)
        # Allow occasional higher-than-usual legitimate purchases (up to 1.8x max)
        cap = float(max_val) * (1.8 if random.random() < 0.04 else 1.0)
        amount = max(10.0, min(amount, cap))

    # Realistic IP/device/location variation so normal users aren't pinned to constants
    ip_val = profile["ip"] if random.random() < 0.78 else _generate_ip()
    if random.random() < 0.80:
        device_val, os_val = profile["device"], profile["os"]
    else:
        device_val = random.choices(DEVICE_TYPES, weights=[0.42, 0.30, 0.22, 0.06])[0]
        os_val = random.choice(OS_TYPES)

    if random.random() < 0.08:
        # Domestic travel
        city_name, lat, lng = random.choice(CITIES)
        lat_off = np.random.normal(0, 0.15)
        lng_off = np.random.normal(0, 0.15)
    else:
        city_name = profile["home_city"]
        lat, lng = profile["home_lat"], profile["home_lng"]
        lat_off = np.random.normal(0, 0.10)
        lng_off = np.random.normal(0, 0.10)

    # 72% repeat favorite merchant, 28% new merchant
    if random.random() < 0.72:
        merchant_id = random.choice(profile["fav_merchants"])
    else:
        merchant_id = f"MER{random.randint(1000, 9999)}"

    return {
        "transaction_id": f"TXN{tx_id:06d}",
        "user_id": f"USR{user_idx:04d}",
        "upi_id": profile["upi_id"],
        "amount": amount,
        "merchant_category": category,
        "merchant_id": merchant_id,
        "location_city": city_name,
        "location_lat": round(lat + lat_off, 6),
        "location_lng": round(lng + lng_off, 6),
        "timestamp": timestamp,
        "payment_type": random.choice(PAYMENT_TYPES),
        "device_type": device_val,
        "ip_address": ip_val,
        "os_type": os_val,
        "bank_name": profile["bank"] if random.random() < 0.85 else random.choice(BANK_NAMES),
        "is_fraud": 0,
    }


def _generate_fraudulent_transaction(
    tx_id: int,
    user_idx: int,
    profile: dict,
    timestamp: datetime,
) -> dict:
    category = random.choices(MERCHANT_CATEGORIES, weights=FRAUD_CATEGORY_WEIGHTS)[0]
    _, max_val = CATEGORY_LIMITS[category]

    # Blended, realistic fraud amount distribution
    roll = random.random()
    if roll < 0.50:
        # High-value spikes exceeding typical category bounds
        if random.random() < 0.55:
            amount = round(float(np.random.uniform(max_val * 1.4, max_val * 6.0)), 2)
        else:
            amount = round(float(np.random.lognormal(mean=10.6, sigma=1.1)), 2)
        amount = min(amount, 5_000_000.0)
    elif roll < 0.94:
        # Mid-tier blended fraud overlapping legitimate spend
        amount = round(float(np.random.uniform(1_500.0, 65_000.0)), 2)
    else:
        # Rare micro-probe testing (6% of fraud)
        amount = round(float(np.random.uniform(1.0, 60.0)), 2)

    # 35% session hijack / malware / shared NAT reuses the victim's existing IP
    ip_val = profile["ip"] if random.random() < 0.35 else _generate_ip()

    # 45% of fraud uses the victim's normal device/OS (account compromise / phishing)
    if random.random() < 0.45:
        device_val, os_val = profile["device"], profile["os"]
    else:
        device_val = random.choices(DEVICE_TYPES, weights=[0.28, 0.22, 0.36, 0.14])[0]
        os_val = random.choices(OS_TYPES, weights=[0.18, 0.14, 0.12, 0.12, 0.28, 0.16])[0]

    # 30% local / same-city fraud, 70% remote mismatch
    if random.random() < 0.30:
        city_name = profile["home_city"]
        lat_val = profile["home_lat"] + np.random.normal(0, 0.18)
        lng_val = profile["home_lng"] + np.random.normal(0, 0.18)
    else:
        city_name, lat, lng = random.choice(CITIES)
        lat_val = lat + np.random.uniform(0.8, 4.5) * random.choice([-1, 1])
        lng_val = lng + np.random.uniform(0.8, 4.5) * random.choice([-1, 1])

    # 25% compromised recurring merchant, 75% unfamiliar merchant
    if random.random() < 0.25:
        merchant_id = random.choice(profile["fav_merchants"])
    else:
        merchant_id = f"MER{random.randint(1000, 9999)}"

    return {
        "transaction_id": f"TXN{tx_id:06d}",
        "user_id": f"USR{user_idx:04d}",
        "upi_id": profile["upi_id"],
        "amount": amount,
        "merchant_category": category,
        "merchant_id": merchant_id,
        "location_city": city_name,
        "location_lat": round(float(lat_val), 6),
        "location_lng": round(float(lng_val), 6),
        "timestamp": timestamp,
        "payment_type": random.choice(PAYMENT_TYPES),
        "device_type": device_val,
        "ip_address": ip_val,
        "os_type": os_val,
        "bank_name": profile["bank"] if random.random() < 0.70 else random.choice(BANK_NAMES),
        "is_fraud": 1,
    }


def _sample_timestamp(base_time: datetime, is_fraud: bool) -> datetime:
    day = random.randint(0, NUM_DAYS - 1)
    if is_fraud:
        # Mild late-night skew (32%) without making late night == fraud
        if random.random() < 0.32:
            hour = random.choice([23, 0, 1, 2, 3, 4])
        else:
            hour = random.randint(0, 23)
    else:
        # Realistic daytime peak with 18% late-night legitimate activity
        if random.random() < 0.18:
            hour = random.choice([23, 0, 1, 2, 3, 4])
        else:
            hour = int(np.clip(np.random.normal(loc=14, scale=4), 5, 22))
    return base_time + timedelta(
        days=day,
        hours=hour,
        minutes=random.randint(0, 59),
        seconds=random.randint(0, 59),
    )


def generate_dataset() -> pd.DataFrame:
    np.random.seed(SEED)
    random.seed(SEED)

    num_fraud = int(NUM_TRANSACTIONS * FRAUD_RATE)
    num_legit = NUM_TRANSACTIONS - num_fraud
    base_time = datetime(2026, 4, 1)
    profiles = _build_user_profiles(NUM_USERS)

    records: list[dict] = []
    for i in range(num_legit):
        uid = random.randint(1, NUM_USERS)
        ts = _sample_timestamp(base_time, is_fraud=False)
        records.append(_generate_legitimate_transaction(i + 1, uid, profiles[uid], ts))

    for i in range(num_fraud):
        uid = random.randint(1, NUM_USERS)
        ts = _sample_timestamp(base_time, is_fraud=True)
        records.append(_generate_fraudulent_transaction(num_legit + i + 1, uid, profiles[uid], ts))

    df = pd.DataFrame(records)
    # Sort chronologically so downstream splits & cumulative behavioral counts have zero future leakage
    df = df.sort_values("timestamp").reset_index(drop=True)
    return df


def main() -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print("=" * 60)
    print("PayGuard – Synthetic Dataset Generator (v3.0.0)")
    print("=" * 60)

    df = generate_dataset()
    df.to_csv(OUTPUT_FILE, index=False)
    print(f"\n> Dataset saved to: {OUTPUT_FILE}")
    print(f"  Total transactions : {len(df):,}")
    print(f"  Legitimate         : {(df['is_fraud'] == 0).sum():,}")
    print(f"  Fraudulent         : {(df['is_fraud'] == 1).sum():,}")
    print(f"  Fraud rate         : {df['is_fraud'].mean():.2%}")
    print(f"  Unique users       : {df['user_id'].nunique()}")
    print(f"  Date range         : {df['timestamp'].min()} -> {df['timestamp'].max()}")


if __name__ == "__main__":
    main()
