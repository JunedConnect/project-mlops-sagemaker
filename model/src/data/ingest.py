"""Write new transactions and their features to SageMaker Feature Store.

This is the Ingest step of the data pipeline (Clean -> Ingest). For the clean
file the Clean step produced, it:

1. Reads the history it needs from the offline store: every transaction from
   LOOKBACK (30 days) before the file's first transaction up to its last one.
   Only trans_num, cc_num, event_time and amt are needed. The card features
   ("transactions in the last 24h", "30-day average") need those earlier
   payments, and they may not be in this file.
2. Skips transactions that are already in the store (matched by trans_num),
   so a file that overlaps an earlier one writes nothing twice.
3. Calculates the features for the new transactions (features.py), with the
   history included in the card windows.
4. Writes:
   - transactions group (offline store): every NEW transaction.
   - cards group (online store): the latest state of each card that had new
     transactions. Writing a card that is already there replaces it.

The two stores are not connected: this script writes to each one separately.

Writes go one record at a time (the Feature Store PutRecord API), spread over
several threads (--workers). Offline records take about 15 minutes to appear
in S3, so a file uploaded within 15 minutes of the previous one may not see
that file's transactions yet.

Run from the model/ folder (this writes to AWS):
    uv run python src/data/ingest.py --input ../dataset/clean/fraud_dataset_2019_q1.parquet \
        --offline-store s3://<bucket>/feature-store/<...>/data \
        --region eu-west-2 \
        --transactions-group mlops-sagemaker-dev-transactions \
        --cards-group mlops-sagemaker-dev-cards \
        --sample-cards 0 --workers 32
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
import numpy as np
import pandas as pd
import pyarrow.dataset as ds
from botocore.config import Config
from pyarrow import fs

from features import FEATURES, LOOKBACK, add_card_features, add_transaction_features

# Columns written to the transactions group: IDs, time, label, merchant, then the 13 features.
TRANSACTION_COLUMNS = ["trans_num", "cc_num", "event_time", "is_fraud", "merchant", *FEATURES]

# The only columns add_card_features needs from earlier transactions.
HISTORY_COLUMNS = ["trans_num", "cc_num", "event_time", "amt"]

# How many rows to turn into records and send at once (keeps memory use low).
CHUNK_ROWS = 20_000


def subfolders(filesystem, path: str) -> dict[int, str]:
    """The date folders inside path, e.g. {2019: ".../year=2019", 2020: ".../year=2020"}."""
    infos = filesystem.get_file_info(fs.FileSelector(path, allow_not_found=True))
    return {int(i.base_name.split("=")[1]): i.path
            for i in infos if i.type == fs.FileType.Directory and "=" in i.base_name}


def read_history(store: str, region: str, start, end) -> pd.DataFrame:
    """Transactions already in the offline store with event_time from start to end.

    AWS files offline records into year=/month=/day=/hour= folders by event
    time, so only the months that overlap start..end are read, not the whole
    store. Within those, a transaction written more than once counts once
    (its latest write), and records marked as deleted are ignored.
    """
    if store.startswith("s3://"):
        filesystem, root = fs.S3FileSystem(region=region), store.removeprefix("s3://")
    else:
        filesystem, root = fs.LocalFileSystem(), store   # a local copy, for testing

    files = []
    for year, year_path in subfolders(filesystem, root).items():
        for month, month_path in subfolders(filesystem, year_path).items():
            month_start = pd.Timestamp(year=year, month=month, day=1)
            if month_start > end or month_start + pd.offsets.MonthBegin(1) <= start:
                continue
            files += [i.path for i in filesystem.get_file_info(fs.FileSelector(month_path, recursive=True))
                      if i.type == fs.FileType.File and i.size > 0]
    if not files:
        return pd.DataFrame(columns=HISTORY_COLUMNS)

    # partitioning=None: do not turn the folder names into columns ("hour" is also a feature).
    df = (ds.dataset(files, filesystem=filesystem, format="parquet", partitioning=None)
            .to_table(columns=[*HISTORY_COLUMNS, "write_time", "is_deleted"]).to_pandas())
    df = df[~df["is_deleted"].astype(bool)]
    df = df.sort_values("write_time", ascending=False).drop_duplicates(subset="trans_num")
    # The store keeps event_time as ISO-8601 text; make it a real date again.
    df["event_time"] = pd.to_datetime(df["event_time"], utc=True).dt.tz_localize(None)
    df = df[(df["event_time"] >= start) & (df["event_time"] <= end)]
    return df[HISTORY_COLUMNS].reset_index(drop=True)


def card_state(df: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """The latest state of each card that has new transactions: profile plus recent history.

    df holds the history and the new transactions together. Unlike the
    training features (which only count EARLIER transactions), these windows
    include the latest transaction, because at serving time it is in the past.
    The record's event_time is the latest transaction's time, so the KServe
    transformer can work out "seconds since last transaction" from it.
    The profile (date of birth, home, city size) comes from the new rows,
    because the history only holds the four columns above.
    """
    df = df.sort_values(["cc_num", "event_time", "trans_num"]).reset_index(drop=True)
    by_card = df.groupby("cc_num", sort=False)

    def rolling(window: str, how: str) -> np.ndarray:
        # No closed="left" here: the window includes the current transaction.
        r = by_card.rolling(window, on="event_time")["amt"]
        return getattr(r, how)().to_numpy()

    state = pd.DataFrame({
        "cc_num": df["cc_num"],
        "event_time": df["event_time"],
        "card_txn_count_1h": rolling("1h", "count"),
        "card_txn_count_24h": rolling("24h", "count"),
        "card_amt_sum_24h": rolling("24h", "sum"),
        "card_amt_mean_30d": rolling("30D", "mean"),
    })
    # Each card's last row, for the cards that had new transactions.
    state = state.groupby("cc_num").tail(1)
    state = state[state["cc_num"].isin(new["cc_num"])]

    profile = (new.sort_values("event_time").groupby("cc_num").tail(1)
                  [["cc_num", "dob", "city_pop", "lat", "long"]].copy())
    profile["dob"] = profile["dob"].dt.strftime("%Y-%m-%d")
    return state.merge(profile, on="cc_num").reset_index(drop=True)


def to_records(df: pd.DataFrame) -> list[list[dict]]:
    """Turn rows into Feature Store records: a list of name / value-as-text pairs.

    Empty values are left out (Feature Store allows missing features).
    Times are sent as ISO-8601 text, which is what the event_time feature expects.
    """
    df = df.copy()
    df["event_time"] = df["event_time"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        [{"FeatureName": name, "ValueAsString": str(value)}
         for name, value in row.items() if not pd.isna(value)]
        for row in df.to_dict("records")
    ]


def write(client, group: str, df: pd.DataFrame, workers: int) -> None:
    """Send every row of df to a feature group, several at a time."""
    def put(record):
        client.put_record(FeatureGroupName=group, Record=record)

    start = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for first in range(0, len(df), CHUNK_ROWS):
            # list() waits for the chunk and raises the first error, if any.
            list(pool.map(put, to_records(df.iloc[first:first + CHUNK_ROWS])))
            done = min(first + CHUNK_ROWS, len(df))
            print(f"  {group}: {done:,} / {len(df):,} written ({time.time() - start:.0f}s)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Clean Parquet file from clean.py, or a folder holding it.")
    parser.add_argument("--offline-store", required=True,
                        help="S3 folder of the transactions group's offline store.")
    parser.add_argument("--region", required=True)
    parser.add_argument("--transactions-group", required=True)
    parser.add_argument("--cards-group", required=True)
    parser.add_argument("--sample-cards", type=int, required=True,
                        help="Only use this many cards, the same ones in every file (0 = all). Handy for a quick test.")
    parser.add_argument("--workers", type=int, required=True,
                        help="How many records to send at the same time.")
    args = parser.parse_args()

    start = time.time()
    new = pd.read_parquet(args.input)
    if args.sample_cards:
        # Keep whole cards, not random rows, so each card keeps its full history.
        # Take the lowest card numbers rather than a random pick, so every file
        # keeps the SAME cards and their history carries over from file to file.
        keep = new["cc_num"].drop_duplicates().nsmallest(args.sample_cards)
        new = new[new["cc_num"].isin(keep)]
    print(f"Read {len(new):,} clean transactions")

    history = read_history(args.offline_store, args.region,
                           new["event_time"].min() - LOOKBACK, new["event_time"].max())
    history = history[history["cc_num"].isin(new["cc_num"])]
    print(f"Read {len(history):,} earlier transactions of these cards from the offline store")

    already = new["trans_num"].isin(history["trans_num"])
    new = new[~already].copy()
    print(f"Skipped {already.sum():,} transactions already in the store; {len(new):,} are new")
    if new.empty:
        print("Nothing new to write")
        return

    new = add_transaction_features(new)

    # Card features: calculated over the earlier transactions plus the new ones.
    both = new[HISTORY_COLUMNS]
    if not history.empty:
        both = pd.concat([history, both], ignore_index=True)
    both = add_card_features(both)

    # Add the card features to the new transactions only.
    card_columns = [c for c in both.columns if c not in HISTORY_COLUMNS]
    transactions = (new.merge(both[["trans_num", *card_columns]], on="trans_num")
                       [TRANSACTION_COLUMNS].sort_values("event_time"))
    cards = card_state(both, new)
    print(f"Calculated features in {time.time() - start:.0f}s")

    # Retries with back-off if AWS asks us to slow down.
    client = boto3.client(
        "sagemaker-featurestore-runtime", region_name=args.region,
        config=Config(max_pool_connections=args.workers,
                      retries={"max_attempts": 10, "mode": "adaptive"}))

    print(f"Writing {len(cards):,} cards to the online store")
    write(client, args.cards_group, cards, args.workers)

    print(f"Writing {len(transactions):,} transactions to the offline store")
    write(client, args.transactions_group, transactions, args.workers)

    print(f"Done in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
