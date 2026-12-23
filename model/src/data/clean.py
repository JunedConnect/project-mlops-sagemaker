"""Clean the raw transactions: the first step of the data pipeline.

Raw data comes in exactly as the producer sent it. This script turns it into a
tidy, trusted file for the Ingest step to read:

1. Keep only the columns the project uses. The personal columns (names,
   street, city, state, zip, job, gender) and the unused ones (row number,
   unix_time) are never loaded, so they never reach the clean data.
2. Give columns proper types: real dates, and the card number as a whole number.
3. Tidy values: strip the "fraud_" prefix the dataset's generator put on
   every merchant name.
4. Check the data. Duplicate transactions are dropped; anything else wrong
   (missing values, impossible amounts or locations) stops the script, so bad
   data never reaches the feature store.
5. Sort by time and save as Parquet.

--input can be one CSV file or a folder of them (in the pipeline it is the folder
SageMaker copies the raw file into).

Run from the model/ folder:
    uv run python src/data/clean.py --input ../dataset/split/fraud_dataset_2019_q1.csv \
        --output ../dataset/clean/fraud_dataset_2019_q1.parquet
"""

import argparse
import time
from pathlib import Path

import pandas as pd

# Raw column name -> clean column name. Only these columns are read.
COLUMNS = {
    "trans_num": "trans_num",                 # transaction ID
    "trans_date_trans_time": "event_time",    # when it happened
    "cc_num": "cc_num",                       # card ID
    "merchant": "merchant",
    "category": "category",
    "amt": "amt",
    "lat": "lat",                             # cardholder's home
    "long": "long",
    "merch_lat": "merch_lat",                 # merchant's location
    "merch_long": "merch_long",
    "city_pop": "city_pop",
    "dob": "dob",
    "is_fraud": "is_fraud",                   # the answer
}


def check(df: pd.DataFrame) -> None:
    """Stop with a clear message if the data is not usable."""
    problems = []
    missing = df.isna().sum()
    if missing.any():
        problems.append(f"missing values: {missing[missing > 0].to_dict()}")
    if (df["amt"] <= 0).any():
        problems.append(f"{(df['amt'] <= 0).sum()} amounts are zero or negative")
    if not df["is_fraud"].isin([0, 1]).all():
        problems.append("is_fraud has values other than 0 and 1")
    for column, limit in [("lat", 90), ("merch_lat", 90), ("long", 180), ("merch_long", 180)]:
        if (df[column].abs() > limit).any():
            problems.append(f"{column} has impossible values")
    if problems:
        raise ValueError("Raw data failed checks: " + "; ".join(problems))


def clean(files: list[Path]) -> pd.DataFrame:
    """Read raw CSV files and return them as one clean table. src/drift_detection/send_payments.py uses it too."""
    df = pd.concat([pd.read_csv(f, usecols=list(COLUMNS), dtype={"cc_num": "int64"})
                    for f in files], ignore_index=True)
    df = df.rename(columns=COLUMNS)[list(COLUMNS.values())]
    print(f"Read {len(df):,} raw rows from {len(files)} file(s)")

    df["event_time"] = pd.to_datetime(df["event_time"])
    df["dob"] = pd.to_datetime(df["dob"])
    df["merchant"] = df["merchant"].str.removeprefix("fraud_")

    check(df)

    before = len(df)
    df = df.drop_duplicates(subset="trans_num")
    print(f"Dropped {before - len(df):,} duplicate transactions")

    # trans_num breaks ties, so payments in the same second always come out in the same order.
    return df.sort_values(["event_time", "trans_num"]).reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Raw CSV file, or a folder of them.")
    parser.add_argument("--output", required=True, help="Clean Parquet file to write.")
    args = parser.parse_args()

    start = time.time()
    source = Path(args.input)
    files = sorted(source.glob("*.csv")) if source.is_dir() else [source]
    if not files:
        raise ValueError(f"No CSV files found in {source}")
    df = clean(files)

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.output, index=False)
    print(f"Saved {len(df):,} clean rows x {df.shape[1]} columns to {args.output} "
          f"in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
