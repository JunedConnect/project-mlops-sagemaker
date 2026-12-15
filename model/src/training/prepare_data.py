"""Split the features into train, validation and test sets by time.

The oldest --train-share of transactions -> train, the next --val-share ->
validation, and the newest rest -> test (the pipeline uses 0.7 and 0.2,
so 70% / 20% / 10%).

The split is by time, not random, so the model is always tested on
transactions that happened after the ones it learned from, like in real life.

Run from the model/ folder:
    uv run python src/training/prepare_data.py --input ../dataset/features.parquet \
        --output-dir ../dataset/splits --train-share 0.7 --val-share 0.2
"""

import argparse
from pathlib import Path

import pandas as pd


def find_cutoffs(times: pd.Series, train_share: float, val_share: float):
    """Turn the percentages into two cut-off timestamps.

    Splitting on a timestamp (not a row number) means transactions that
    happened at the same moment always land in the same set.
    """
    train_end = times.quantile(train_share)
    val_end = times.quantile(train_share + val_share)
    return train_end, val_end


def split(df: pd.DataFrame, train_end, val_end):
    train = df[df["event_time"] < train_end]
    val = df[(df["event_time"] >= train_end) & (df["event_time"] < val_end)]
    test = df[df["event_time"] >= val_end]
    return {"train": train, "validation": val, "test": test}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--train-share", type=float, required=True)
    parser.add_argument("--val-share", type=float, required=True)
    args = parser.parse_args()

    df = pd.read_parquet(args.input)
    df = df.sort_values("event_time").reset_index(drop=True)

    train_end, val_end = find_cutoffs(df["event_time"], args.train_share, args.val_share)
    parts = split(df, train_end, val_end)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    print(f"{'set':<11}{'rows':>11}{'share':>8}{'fraud':>8}{'fraud %':>9}   dates")
    for name, part in parts.items():
        part.to_parquet(out / f"{name}.parquet", index=False)
        print(f"{name:<11}{len(part):>11,}{len(part) / len(df):>8.1%}"
              f"{part['is_fraud'].sum():>8,}{part['is_fraud'].mean():>9.2%}   "
              f"{part['event_time'].min():%Y-%m-%d} to {part['event_time'].max():%Y-%m-%d}")
    print(f"\nSaved to {out}/")


if __name__ == "__main__":
    main()
