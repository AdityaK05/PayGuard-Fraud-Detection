"""
PayGuard – Synthetic UPI Transaction Dataset Generator
=======================================================
Generates a realistic synthetic dataset of UPI transactions with injected
fraud patterns for training the hybrid fraud detection pipeline.

Fraud patterns modeled:
  - High-value transactions at unusual hours (late night)
  - Rapid transaction bursts (velocity attacks)
  - Geographic anomalies (location mismatches)
  - Device / OS switching between consecutive transactions
  - Unusual merchant categories for the user profile

Output: ml/datasets/upi_transactions.csv (~10,000 rows, ~5% fraud rate)
"""

import os
import random
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SEED = 42
NUM_TRANSACTIONS = 15_000
FRAUD_RATE = 0.05
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "datasets")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "upi_transactions.csv")

MERCHANT_CATEGORIES = [
    "grocery", "electronics", "food_delivery", "travel", "fuel",
    "entertainment", "utilities", "healthcare", "education", "fashion",
    "jewellery", "real_estate", "insurance", "gaming", "charity", "crypto", "betting",
]

# (Mean, Max) for normal legitimate transactions
CATEGORY_LIMITS = {
    "grocery": (1500, 10000),
    "food_delivery": (500, 3000),
    "entertainment": (1000, 5000),
    "utilities": (2000, 15000),
    "fuel": (2000, 10000),
    "fashion": (3000, 20000),
    "electronics": (15000, 100000),
    "travel": (10000, 80000),
    "healthcare": (5000, 50000),
    "education": (20000, 150000),
    "jewellery": (30000, 300000),
    "real_estate": (50000, 500000),
    "insurance": (10000, 50000),
    "gaming": (1000, 10000),
    "charity": (1000, 10000),
    "crypto": (50000, 500000),
    "betting": (5000, 50000),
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

np.random.seed(SEED)
random.seed(SEED)


def _generate_upi_id(user_idx: int) -> str:
    """Generate a realistic UPI ID."""
    prefixes = ["user", "pay", "txn", "upi"]
    banks = ["oksbi", "okaxis", "okicici", "okhdfcbank", "ybl", "paytm", "apl"]
    prefix = random.choice(prefixes)
    bank = random.choice(banks)
    return f"{prefix}{user_idx:04d}@{bank}"


def _generate_merchant_id() -> str:
    """Generate a merchant identifier."""
    return f"MER{random.randint(1000, 9999)}"


def _generate_ip() -> str:
    """Generate a plausible Indian IP address."""
    first_octet = random.choice([103, 106, 117, 122, 157, 182, 203])
    return f"{first_octet}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"


def _generate_legitimate_transaction(
    tx_id: int,
    user_idx: int,
    base_time: datetime,
) -> dict:
    """Create a single legitimate transaction with realistic distributions."""
    city_name, lat, lng = random.choice(CITIES)
    
    category = random.choice(MERCHANT_CATEGORIES)
    mean_val, max_val = CATEGORY_LIMITS.get(category, (2000, 20000))
    
    # Realistic Indian UPI amount distribution:
    # ~25% everyday small payments (Rs. 5 - Rs. 500: chai, snacks, auto, recharge, micro P2P)
    # ~75% category-scaled lognormal payments
    if random.random() < 0.25 and category not in ("real_estate", "jewellery", "crypto"):
        amount = round(random.uniform(5.0, 500.0), 2)
    else:
        mu = np.log(mean_val) - 0.5
        amount = round(np.random.lognormal(mean=mu, sigma=1.0), 2)
        amount = max(10.0, min(amount, float(max_val)))

    # Legitimate transactions happen at all hours, peaking during the day
    if random.random() < 0.20:
        hour = random.randint(0, 23)
    else:
        hour = int(np.random.normal(loc=14, scale=4))
        hour = max(0, min(hour, 23))

    timestamp = base_time + timedelta(
        days=random.randint(0, 89),
        hours=hour,
        minutes=random.randint(0, 59),
        seconds=random.randint(0, 59),
    )

    # Consistent IP and Device per user, with realistic overlap (15% web/desktop usage)
    rng = random.Random(user_idx)
    user_ip = f"{rng.choice([103, 106, 117, 122, 157, 182, 203])}.{rng.randint(0,255)}.{rng.randint(0,255)}.{rng.randint(1,254)}"
    user_device = rng.choice(["android", "ios", "android", "ios", "web"])
    user_os = rng.choice(["android_13", "android_14", "ios_17", "ios_18", "windows"])

    device_val = user_device if random.random() < 0.85 else random.choice(DEVICE_TYPES)
    os_val = user_os if random.random() < 0.85 else random.choice(OS_TYPES)
    ip_val = user_ip if random.random() < 0.90 else _generate_ip()

    # Realistic metro spread (±0.25 deg) with occasional domestic travel (5%)
    if random.random() < 0.05:
        lat_off = np.random.uniform(-3.0, 3.0)
        lng_off = np.random.uniform(-3.0, 3.0)
    else:
        lat_off = np.random.normal(0, 0.12)
        lng_off = np.random.normal(0, 0.12)

    return {
        "transaction_id": f"TXN{tx_id:06d}",
        "user_id": f"USR{user_idx:04d}",
        "upi_id": _generate_upi_id(user_idx),
        "amount": amount,
        "merchant_category": category,
        "merchant_id": _generate_merchant_id(),
        "location_city": city_name,
        "location_lat": round(lat + lat_off, 6),
        "location_lng": round(lng + lng_off, 6),
        "timestamp": timestamp,
        "payment_type": random.choice(PAYMENT_TYPES),
        "device_type": device_val,
        "ip_address": ip_val,
        "os_type": os_val,
        "bank_name": random.choice(BANK_NAMES),
        "is_fraud": 0,
    }


def _generate_fraudulent_transaction(
    tx_id: int,
    user_idx: int,
    base_time: datetime,
) -> dict:
    """
    Create a fraudulent transaction by injecting anomalous patterns:
      - Occurs at ANY time of day (to prevent time-overfitting)
      - Variable high amounts
      - Device/OS mismatch (simulating account takeover)
      - Location mismatch (simulating remote fraudster)
      - High-risk merchants
    """
    city_name, lat, lng = random.choice(CITIES)
    # Realistic fraud location spread (mostly remote, 25% local takeover)
    if random.random() < 0.25:
        lat_offset = np.random.normal(0, 0.2)
        lng_offset = np.random.normal(0, 0.2)
    else:
        lat_offset = np.random.uniform(1.0, 5.0) * random.choice([-1, 1])
        lng_offset = np.random.uniform(1.0, 5.0) * random.choice([-1, 1])

    # Fraud skews slightly toward late night (40%) but occurs at all hours
    if random.random() < 0.40:
        hour = random.choice([23, 0, 1, 2, 3, 4])
    else:
        hour = random.randint(0, 23)

    category = random.choice(["jewellery", "real_estate", "gaming", "electronics", "charity", "crypto", "betting", "grocery", "travel"])
    _, max_val = CATEGORY_LIMITS.get(category, (2000, 20000))

    # Realistic fraud amounts (avoid making small amounts automatically look fraudulent!)
    roll = random.random()
    if roll < 0.65:
        # High-value anomalies exceeding category limits
        if random.random() < 0.5:
            amount = round(np.random.uniform(max_val * 2, max_val * 8), 2)
        else:
            amount = round(np.random.lognormal(mean=10.5, sigma=1.1), 2)
        amount = min(amount, 5_000_000.0)
    elif roll < 0.95:
        # Mid-to-high blended fraud
        amount = round(np.random.uniform(5_000.0, 80_000.0), 2)
    else:
        # Rare micro-probe testing (5% of fraud instead of 30%)
        amount = round(np.random.uniform(1.0, 50.0), 2)

    timestamp = base_time + timedelta(
        days=random.randint(0, 89),
        hours=hour,
        minutes=random.randint(0, 59),
        seconds=random.randint(0, 59),
    )

    # 50% unusual device/OS, 50% normal mobile to prevent brittle device overfitting
    device_choices = DEVICE_TYPES[2:] if random.random() < 0.50 else DEVICE_TYPES[:2]
    os_choices = OS_TYPES[4:] if random.random() < 0.50 else OS_TYPES[:4]

    return {
        "transaction_id": f"TXN{tx_id:06d}",
        "user_id": f"USR{user_idx:04d}",
        "upi_id": _generate_upi_id(user_idx),
        "amount": amount,
        "merchant_category": category,
        "merchant_id": _generate_merchant_id(),
        "location_city": city_name,
        "location_lat": round(lat + lat_offset, 6),
        "location_lng": round(lng + lng_offset, 6),
        "timestamp": timestamp,
        "payment_type": random.choice(PAYMENT_TYPES),
        "device_type": random.choice(device_choices),
        "ip_address": _generate_ip(),
        "os_type": random.choice(os_choices),
        "bank_name": random.choice(BANK_NAMES),
        "is_fraud": 1,
    }


def generate_dataset() -> pd.DataFrame:
    """
    Generate the full synthetic dataset with the target fraud rate.

    Returns:
        pd.DataFrame with NUM_TRANSACTIONS rows.
    """
    num_fraud = int(NUM_TRANSACTIONS * FRAUD_RATE)
    num_legit = NUM_TRANSACTIONS - num_fraud
    num_users = 500  # simulate 500 unique users
    base_time = datetime(2026, 4, 1)

    records: list[dict] = []

    # --- Legitimate transactions ---
    for i in range(num_legit):
        user_idx = random.randint(1, num_users)
        records.append(_generate_legitimate_transaction(i + 1, user_idx, base_time))

    # --- Fraudulent transactions ---
    for i in range(num_fraud):
        user_idx = random.randint(1, num_users)
        records.append(
            _generate_fraudulent_transaction(num_legit + i + 1, user_idx, base_time)
        )

    df = pd.DataFrame(records)
    df = df.sample(frac=1, random_state=SEED).reset_index(drop=True)

    return df


def main() -> None:
    """Generate and save the synthetic dataset."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 60)
    print("PayGuard – Synthetic Dataset Generator")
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
    print(f"  Columns            : {list(df.columns)}")


if __name__ == "__main__":
    main()
