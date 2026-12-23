"""Compare the model's recent traffic with what it was trained and tested on. No fraud labels needed.

Data drift        the features in the logs vs the model's train.parquet
Prediction drift  the fraud scores in the logs vs the scores the same model gives test.parquet

Both use PSI, which compares how two lists of values are spread out: 0 means the same,
above 0.1 is worth watching, above 0.25 is drift. The share of transactions flagged as fraud
is compared too: fraud is so rare that it can double without the score PSI noticing.

The logs are the ones KServe's request logger wrote while the batch was sent (batch.json,
from send_payments.py). Their folder says which model version answered, e.g. logs/model/fraud-model/predictor/v4/.

Output: data_prediction_drift.json, which performance_concept_drift.py also reads.

The first step of pipeline/drift_detection_pipeline.py, which passes every argument.
"""

import argparse
import base64
import json
import tarfile
import tempfile
from pathlib import Path

import boto3
import joblib
import numpy as np
import pandas as pd

# PSI divides by each bucket's share, so an empty bucket counts as this instead of 0
MIN_SHARE = 0.0001


def read_logs(s3, bucket: str, prefix: str, start: pd.Timestamp, end: pd.Timestamp):
    """The features and fraud scores logged between start and end, and the model version that gave them."""
    keys = [obj["Key"]
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
            for obj in page.get("Contents", [])
            if start <= obj["LastModified"] <= end]
    if not keys:
        raise ValueError(f"No logs in s3://{bucket}/{prefix} between {start} and {end}")

    versions = {key.removeprefix(prefix).split("/")[0].removeprefix("v") for key in keys}
    if len(versions) > 1:
        raise ValueError(f"The model changed while the batch was sent, the logs are from versions {sorted(versions)}")

    features, scores = [], []
    for key in keys:
        for record in json.load(s3.get_object(Bucket=bucket, Key=key)["Body"]):
            # A file can start with requests from just before the window
            if pd.Timestamp(record["occurrenceTime"]) < start:
                continue
            body = json.loads(base64.b64decode(record["bytes"]))
            if record["reqType"].endswith(".request"):
                features += [{name: value[0] for name, value in row.items()} for row in body["instances"]]
            else:
                # [P(not fraud), P(fraud)] for each transaction
                scores += [row[1] for row in body.get("predictions", [])]
    if not features or not scores:
        raise ValueError(f"Found {len(features)} requests and {len(scores)} answers in the logs, need both")
    return pd.DataFrame(features), pd.Series(scores), versions.pop()


def load_reference(s3, sm, model_group: str, version: str, folder: Path):
    """The model version, its metadata, and the train and test sets from its training run."""
    group_arn = sm.describe_model_package_group(ModelPackageGroupName=model_group)["ModelPackageGroupArn"]
    model_uri = sm.describe_model_package(
        ModelPackageName=f"{group_arn.replace(':model-package-group/', ':model-package/')}/{version}"
    )["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    # .../runs/<run id>/model/... and .../runs/<run id>/splits/... belong to the same run
    run_folder = model_uri.split("/model/")[0]

    for uri in (model_uri, f"{run_folder}/splits/train.parquet", f"{run_folder}/splits/test.parquet"):
        bucket, key = uri.removeprefix("s3://").split("/", 1)
        s3.download_file(bucket, key, str(folder / Path(key).name))
    with tarfile.open(folder / "model.tar.gz") as tar:
        tar.extractall(folder, filter="data")
    return (joblib.load(folder / "model.joblib"), json.loads((folder / "metadata.json").read_text()),
            pd.read_parquet(folder / "train.parquet"), pd.read_parquet(folder / "test.parquet"))


def psi(old: pd.Series, new: pd.Series) -> float:
    """How differently two lists of values are spread out.

    The old values are cut into about 10 equal buckets, then both lists are counted into them.
    Text values and empty values get their own buckets.
    """
    if pd.api.types.is_numeric_dtype(old):
        edges = np.unique(old.dropna().quantile(np.arange(0.1, 1, 0.1)))
        old, new = (pd.Series(np.searchsorted(edges, v)).where(v.notna().to_numpy(), "empty")
                    for v in (old, new.astype(float)))
    old_share, new_share = old.value_counts(normalize=True).align(new.value_counts(normalize=True), fill_value=0)
    old_share, new_share = old_share.clip(lower=MIN_SHARE), new_share.clip(lower=MIN_SHARE)
    return float(((new_share - old_share) * np.log(new_share / old_share)).sum())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--logs-prefix", required=True, help="Folder with one subfolder of logs per model version")
    parser.add_argument("--model-group", required=True)
    parser.add_argument("--batch-dir", required=True, help="Folder with the batch's batch.json")
    parser.add_argument("--psi-watch", type=float, required=True)
    parser.add_argument("--psi-drift", type=float, required=True)
    parser.add_argument("--flag-rate-change", type=float, required=True,
                        help="2 means drift if the flag rate doubles or halves")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    s3 = boto3.client("s3", region_name=args.region)
    sm = boto3.client("sagemaker", region_name=args.region)

    def status(value: float) -> str:
        return "drift" if value > args.psi_drift else "watch" if value > args.psi_watch else "fine"

    window = json.loads((Path(args.batch_dir) / "batch.json").read_text())
    features, scores, version = read_logs(s3, args.bucket, args.logs_prefix,
                                          pd.Timestamp(window["from"]), pd.Timestamp(window["to"]))
    model, metadata, train, test = load_reference(s3, sm, args.model_group, version, Path(tempfile.mkdtemp()))
    print(f"Read {len(features):,} requests and {len(scores):,} answers from the logs")

    # Data drift
    feature_psi = {name: psi(train[name], features[name]) for name in metadata["features"]}
    drifted = [name for name, value in feature_psi.items() if status(value) == "drift"]

    # Prediction drift. Training did not save its test scores, so the model gives them again here.
    test_scores = pd.Series(model.predict_proba(test[metadata["features"]])[:, 1])
    score_psi = psi(test_scores, scores)
    old_rate = float((test_scores >= metadata["threshold"]).mean())
    new_rate = float((scores >= metadata["threshold"]).mean())
    rate_moved = not old_rate / args.flag_rate_change <= new_rate <= old_rate * args.flag_rate_change
    prediction_drift = status(score_psi) == "drift" or rate_moved

    found = f"{new_rate:.2%} (was {old_rate:.2%} on the test data)"
    limits = f"below {old_rate / args.flag_rate_change:.2%} or above {old_rate * args.flag_rate_change:.2%}"

    # Markdown, also shown on the GitHub run page
    lines = [f"- **Model:** v{version}",
             f"- **New payments data:** the {len(features):,} payments send_payments.py sent to the live model",
             "- **Training data and test data:** the payments the model was trained and tested on", "",
             f"#### 1. Data drift: {'yes' if drifted else 'no'}",
             f"Does the new payments data look like the training data? "
             f"PSI 0 means the same, drift if above {args.psi_drift}.", "",
             f"| {'Feature':<20} | PSI   | Result |",
             f"|{'-' * 22}|-------|--------|"]
    lines += [f"| {name:<20} | {value:.3f} | {status(value):<6} |" for name, value in feature_psi.items()]
    lines += ["",
              f"#### 2. Prediction drift: {'yes' if prediction_drift else 'no'}",
              "Does the model answer the new payments data like it answered the test data?", "",
              f"| {'Check':<32} | {'Found':<38} | {'Drift if':<26} | Result |",
              f"|{'-' * 34}|{'-' * 40}|{'-' * 28}|--------|",
              f"| {'Payments flagged as fraud':<32} | {found:<38} | {limits:<26} | {'drift' if rate_moved else 'fine':<6} |",
              f"| {'Difference in fraud scores (PSI)':<32} | {score_psi:<38.3f} | "
              f"{f'above {args.psi_drift}':<26} | {status(score_psi):<6} |"]
    summary = "\n".join(lines)
    print(f"\n{summary}")

    report = {
        "model_version": version,
        **window,
        "requests": len(features),
        "data_drift": {
            "drift": bool(drifted),
            "features": {name: {"psi": round(value, 4), "status": status(value)}
                         for name, value in feature_psi.items()},
        },
        "prediction_drift": {
            "drift": prediction_drift,
            "score_psi": round(score_psi, 4),
            "flag_rate_test": old_rate,
            "flag_rate_now": new_rate,
        },
        "summary": summary,
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data_prediction_drift.json").write_text(json.dumps(report, indent=2))
    print(f"Saved {out / 'data_prediction_drift.json'}")


if __name__ == "__main__":
    main()
