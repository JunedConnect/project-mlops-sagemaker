"""Check whether the model is still good, now that we know which transactions were fraud.

Marks the answers the model gave during a replay (answers.csv, from replay.py) and compares the
result with its test scores from training (evaluation.json). The model is not run again.

Performance and data drift together give the conclusion:

    performance   data drift   conclusion
    fine          no           all good
    fine          yes          the transactions changed, the model copes
    dropped       yes          the transactions changed, probably why the model struggles
    dropped       no           likely concept drift: same transactions, but fraud looks different

The data drift result comes from data_prediction_drift.py, which runs first.

Output: performance_concept_drift.json

The second step of pipeline/drift_detection_pipeline.py, which passes every argument.
"""

import argparse
import json
from pathlib import Path

import boto3
import pandas as pd
from sklearn.metrics import average_precision_score, precision_score, recall_score


def training_scores(region: str, model_group: str, version: str) -> dict:
    """The model version's test scores, from the evaluation.json it was registered with."""
    sm = boto3.client("sagemaker", region_name=region)
    group_arn = sm.describe_model_package_group(ModelPackageGroupName=model_group)["ModelPackageGroupArn"]
    uri = sm.describe_model_package(
        ModelPackageName=f"{group_arn.replace(':model-package-group/', ':model-package/')}/{version}"
    )["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]
    bucket, key = uri.removeprefix("s3://").split("/", 1)
    report = json.load(boto3.client("s3", region_name=region).get_object(Bucket=bucket, Key=key)["Body"])
    return {name: metric["value"] for name, metric in report["binary_classification_metrics"].items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True)
    parser.add_argument("--model-group", required=True)
    parser.add_argument("--replay-dir", required=True, help="Folder with the replay's answers.csv and data_prediction_drift.json")
    parser.add_argument("--max-pr-auc-drop", type=float, required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    replay = Path(args.replay_dir)
    drift = json.loads((replay / "data_prediction_drift.json").read_text())
    answers = pd.read_csv(replay / "answers.csv")
    truth, flagged = answers["is_fraud"], answers["fraud"].astype(int)
    if truth.sum() == 0:
        raise ValueError("No real fraud in this replay, so performance cannot be measured. Replay more days")

    before = training_scores(args.region, args.model_group, drift["model_version"])
    now = {
        "pr_auc": float(average_precision_score(truth, answers["probability"])),
        "precision": float(precision_score(truth, flagged, zero_division=0)),
        "recall": float(recall_score(truth, flagged)),
    }

    dropped = before["pr_auc"] - now["pr_auc"] > args.max_pr_auc_drop
    data_drift = drift["data_drift"]["drift"]
    if dropped and data_drift:
        conclusion = "Performance dropped and the transactions changed (data drift)"
    elif dropped:
        conclusion = "Likely concept drift: performance dropped but the transactions look the same"
    elif data_drift:
        conclusion = "The transactions changed (data drift), but the model copes"
    else:
        conclusion = "All good"

    print(f"Model version {drift['model_version']}: {len(answers):,} answers, {int(truth.sum()):,} real fraud\n")
    print(f"{'metric':<12}{'training test':>14}{'now':>9}")
    for name, value in now.items():
        print(f"{name:<12}{before[name]:>14.4f}{value:>9.4f}")
    summary = (f"{conclusion}. PR-AUC {before['pr_auc']:.4f} -> {now['pr_auc']:.4f}, "
               f"recall {before['recall']:.4f} -> {now['recall']:.4f}. "
               f"Model version {drift['model_version']}, {int(truth.sum()):,} real fraud.")
    print(f"\n{summary}")

    report = {
        "model_version": drift["model_version"],
        "transactions": len(answers),
        "real_fraud": int(truth.sum()),
        "before": {name: before[name] for name in now},
        "now": now,
        "performance_dropped": dropped,
        "data_drift": data_drift,
        "conclusion": conclusion,
        "summary": summary,
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "performance_concept_drift.json").write_text(json.dumps(report, indent=2))
    print(f"Saved {out / 'performance_concept_drift.json'}")


if __name__ == "__main__":
    main()
