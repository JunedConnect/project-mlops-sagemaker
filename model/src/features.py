"""Calculate fraud features for every transaction.

Reads the raw transactions CSV, calculates features, and saves one row per
transaction to a Parquet file. Later, the "save" step is replaced by writing
to SageMaker Feature Store.

The golden rule: a transaction's features may only use transactions that
happened BEFORE it. Otherwise the model learns from the future and its test
scores look better than real life.

Run from the model/ folder:
    uv run python src/features.py --input ../dataset/fraud_dataset.csv \
        --output ../dataset/features.parquet --sample-cards 0
"""

import argparse
import time

import numpy as np
import pandas as pd

# Only these columns are read. The personal columns (name, street, job, ...)
# are never loaded. clean.py will remove them properly later.
COLUMNS = [
    "trans_num",              # transaction ID
    "trans_date_trans_time",  # when it happened (the event time)
    "cc_num",                 # card ID
    "merchant",               # merchant ID
    "category",
    "amt",
    "lat", "long",            # customer's home
    "merch_lat", "merch_long",
    "city_pop",
    "dob",
    "is_fraud",               # the answer
]


def load(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, usecols=COLUMNS)
    # A CSV stores dates as text. They must be real dates to do date maths
    # (age, hour, "last 24 hours"), so these two lines are needed here.
    df["event_time"] = pd.to_datetime(df.pop("trans_date_trans_time"))
    df["dob"] = pd.to_datetime(df["dob"])
    return df


def distance_km(lat1, lon1, lat2, lon2):
    """Straight-line distance between two points on Earth (haversine formula)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def add_transaction_features(df: pd.DataFrame) -> pd.DataFrame:
    """Features that only need the transaction itself."""
    df["hour"] = df["event_time"].dt.hour
    df["day_of_week"] = df["event_time"].dt.day_of_week  # 0 = Monday
    df["age"] = (df["event_time"] - df["dob"]).dt.days // 365
    df["distance_km"] = distance_km(df["lat"], df["long"],
                                    df["merch_lat"], df["merch_long"])
    return df


def add_card_features(df: pd.DataFrame) -> pd.DataFrame:
    """Features about the card's recent history, using only earlier transactions.

    closed="left" is what enforces the golden rule: the window is
    [time - window, time), so the current transaction is never counted.
    """
    # Rolling windows need each card's transactions in time order.
    df = df.sort_values(["cc_num", "event_time"]).reset_index(drop=True)
    by_card = df.groupby("cc_num", sort=False)

    def rolling(window: str, how: str) -> np.ndarray:
        r = by_card.rolling(window, on="event_time", closed="left")["amt"]
        return getattr(r, how)().to_numpy()

    # An empty window means "no earlier transactions", so counts and sums are 0.
    df["card_txn_count_1h"] = np.nan_to_num(rolling("1h", "count"))
    df["card_txn_count_24h"] = np.nan_to_num(rolling("24h", "count"))
    df["card_amt_sum_24h"] = np.nan_to_num(rolling("24h", "sum"))
    # A mean of nothing is unknown, so it stays empty. The model handles empty values.
    df["card_amt_mean_30d"] = rolling("30D", "mean")

    # How unusual is this amount for this card? 21.0 means 21x its normal spend.
    df["amt_vs_card_mean_30d"] = df["amt"] / df["card_amt_mean_30d"]

    # Seconds since this card was last used. Empty for a card's first transaction.
    df["secs_since_last_txn"] = by_card["event_time"].diff().dt.total_seconds()
    return df


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--sample-cards", type=int, required=True,
                        help="Only use this many cards (0 = all). Handy for quick test runs.")
    args = parser.parse_args()

    start = time.time()
    df = load(args.input)
    if args.sample_cards:
        # Sample whole cards, not random rows, so each card keeps its full history.
        keep = df["cc_num"].drop_duplicates().sample(args.sample_cards, random_state=42)
        df = df[df["cc_num"].isin(keep)]
    print(f"Loaded {len(df):,} transactions in {time.time() - start:.0f}s")

    df = add_transaction_features(df)
    df = add_card_features(df)

    # Raw columns the model does not need any more.
    df = df.drop(columns=["dob", "lat", "long", "merch_lat", "merch_long"])
    df = df.sort_values("event_time").reset_index(drop=True)

    df.to_parquet(args.output, index=False)
    print(f"Saved {len(df):,} rows x {df.shape[1]} columns to {args.output} "
          f"in {time.time() - start:.0f}s total")


if __name__ == "__main__":
    main()
