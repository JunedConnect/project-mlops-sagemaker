"""Load training data from the offline feature store: the first step of training.

The data pipeline has already calculated every transaction's features and
written them to the transactions feature group. This script only reads them
back; nothing is calculated here.

The offline store is thousands of small Parquet files that AWS writes into
date folders (year=/month=/day=/hour=). SageMaker copies that whole folder
into the job, and this script:

1. Reads all the files as one table.
2. Drops the columns AWS adds (write_time, api_invocation_time, is_deleted),
   and any records marked as deleted.
3. Removes duplicates: if a transaction was written more than once, keep the
   latest write.
4. Keeps only the newest --history-months of data, counted back from the
   newest transaction in the store.
5. Saves features.parquet, the same shape prepare_data.py has always read.

Run from the model/ folder, on a local copy of the offline store (e.g. made
with `aws s3 sync <offline store S3 folder> ../dataset/offline-store`):
    uv run python src/training/load_features.py --input ../dataset/offline-store \
        --output ../dataset/features.parquet --history-months 3
"""

import argparse
import time
from pathlib import Path

import pandas as pd

# Columns AWS adds to every offline record.
AWS_COLUMNS = ["write_time", "api_invocation_time", "is_deleted"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Folder holding the offline store files.")
    parser.add_argument("--output", required=True, help="Parquet file to write.")
    parser.add_argument("--history-months", type=int, required=True,
                        help="How many months of the newest data to keep.")
    args = parser.parse_args()

    start = time.time()
    # partitioning=None: do not turn the date folder names (year=, month=, day=,
    # hour=) into columns. "hour" is also one of our features and would clash.
    df = pd.read_parquet(Path(args.input), partitioning=None)
    print(f"Read {len(df):,} records from the offline store")

    df = df[~df["is_deleted"].astype(bool)]
    before = len(df)
    df = (df.sort_values("write_time", ascending=False)
            .drop_duplicates(subset="trans_num")
            .drop(columns=AWS_COLUMNS))
    print(f"Removed {before - len(df):,} duplicate records")

    # The feature store keeps event_time as ISO-8601 text; make it a real date again.
    df["event_time"] = pd.to_datetime(df["event_time"], utc=True).dt.tz_localize(None)

    newest = df["event_time"].max()
    oldest_kept = newest - pd.DateOffset(months=args.history_months)
    df = df[df["event_time"] > oldest_kept]
    # The dates actually kept: the cut-off is only the limit, the data may start later.
    print(f"Kept {len(df):,} transactions from {df['event_time'].min():%Y-%m-%d} to "
          f"{newest:%Y-%m-%d} (last {args.history_months} months allowed back to {oldest_kept:%Y-%m-%d})")

    df = df.sort_values(["event_time", "trans_num"]).reset_index(drop=True)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.output, index=False)
    print(f"Saved {len(df):,} rows x {df.shape[1]} columns to {args.output} "
          f"in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
