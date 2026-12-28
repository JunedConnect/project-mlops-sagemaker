"""The feature calculations: a library, not a script you run.

ingest.py (the Ingest step of the data pipeline) imports these functions to
calculate the features it writes to the feature store. The KServe transformer
(docker-images/transformer/transformer.py) reuses FEATURES and
add_transaction_features for live payments, so those features are worked out
the same way in training and serving. It gets the card features from the
online store instead.

The golden rule: a transaction's features may only use transactions that
happened BEFORE it. Otherwise the model learns from the future and its test
scores look better than real life.
"""

import numpy as np
import pandas as pd

# The 13 features calculated here, in the order the model uses them.
# ingest.py writes these to the feature store. src/training/train.py keeps an
# identical copy as the model's inputs (the two folders do not import each
# other), so a change here must be made there too.
FEATURES = [
    "category",
    "amt", "city_pop",
    "hour", "day_of_week", "age", "distance_km",
    "card_txn_count_1h", "card_txn_count_24h", "card_amt_sum_24h",
    "card_amt_mean_30d", "amt_vs_card_mean_30d", "secs_since_last_txn",
]

# The longest window the card features look back (card_amt_mean_30d). To
# calculate a transaction's card features correctly, the card's transactions
# from this far back must be included. ingest.py reads this much history from
# the offline store.
LOOKBACK = pd.Timedelta(days=30)


def distance_km(lat1, lon1, lat2, lon2):
    """Straight-line distance between two points on Earth (haversine formula)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def add_transaction_features(df: pd.DataFrame) -> pd.DataFrame:
    """Features that only need the transaction itself (and its cardholder's details)."""
    df["hour"] = df["event_time"].dt.hour
    df["day_of_week"] = df["event_time"].dt.day_of_week  # 0 = Monday
    df["age"] = (df["event_time"] - df["dob"]).dt.days // 365
    df["distance_km"] = distance_km(df["lat"], df["long"],
                                    df["merch_lat"], df["merch_long"])
    return df


def add_card_features(df: pd.DataFrame) -> pd.DataFrame:
    """Features about the card's recent history, using only earlier transactions.

    Needs only trans_num, cc_num, event_time and amt, and every earlier
    transaction of the card within LOOKBACK must be in df, or the counts and
    means come out too low.

    closed="left" is what enforces the golden rule: the window is
    [time - window, time), so the current transaction is never counted.
    """
    # Rolling windows need each card's transactions in time order.
    # trans_num breaks ties between payments in the same second, so results never change.
    df = df.sort_values(["cc_num", "event_time", "trans_num"]).reset_index(drop=True)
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

    # Seconds since this card was last used. Empty if there is no earlier
    # transaction in df (a card's first one, or none within the history given).
    df["secs_since_last_txn"] = by_card["event_time"].diff().dt.total_seconds()
    return df
