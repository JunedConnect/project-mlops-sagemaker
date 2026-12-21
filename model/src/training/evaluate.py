"""Score the trained model on the test set, once, and compare it with the models in use.

The test set has not influenced any decision so far (not training, not the
threshold, not the hyperparameters), so this is the honest estimate of how
the model will do on new transactions.

With --model-group, the models currently in the --compare-stages (e.g. Production
and Development) are downloaded from the Model Registry and scored on the same
test set, so every model is marked on the same new data. The new model has to
beat all of them to go into Development.

Inputs:  model.joblib + metadata.json (from train.py), test.parquet
Output:  evaluation.json, which the SageMaker Pipeline reads to decide whether
         and where to register the model.

Works locally and as a SageMaker Processing Job. In SageMaker the model
arrives zipped as model.tar.gz, so it is unpacked first.

Run from the model/ folder (add --model-group, --region and --compare-stages to compare):
    uv run python src/training/evaluate.py --test ../dataset/splits/test.parquet \
        --model-dir artifacts --output-dir artifacts
"""

import argparse
import json
import tarfile
import tempfile
from pathlib import Path

import boto3
import joblib
import pandas as pd
from sklearn.metrics import (average_precision_score, confusion_matrix,
                             f1_score, precision_score, recall_score,
                             roc_auc_score)


def load_model(model_dir: Path):
    """Load the model and its metadata (the threshold and the feature order)."""
    packed = model_dir / "model.tar.gz"
    if packed.exists():                     # SageMaker hands the model over zipped
        with tarfile.open(packed) as tar:
            tar.extractall(model_dir, filter="data")
    model = joblib.load(model_dir / "model.joblib")
    metadata = json.loads((model_dir / "metadata.json").read_text())
    return model, metadata


def download_model(region: str, s3_uri: str):
    """Download a registered model's model.tar.gz and load it."""
    bucket, key = s3_uri.removeprefix("s3://").split("/", 1)
    folder = Path(tempfile.mkdtemp())
    boto3.client("s3", region_name=region).download_file(bucket, key, str(folder / "model.tar.gz"))
    return load_model(folder)


def score(model, metadata: dict, test: pd.DataFrame):
    """Test scores for one model, using its own features and threshold."""
    X, y = test[metadata["features"]], test["is_fraud"]
    # The model only sees X. y is used afterwards to check its answers.
    probs = model.predict_proba(X)[:, 1]
    flagged = (probs >= metadata["threshold"]).astype(int)
    scores = {
        "pr_auc": average_precision_score(y, probs),
        "roc_auc": roc_auc_score(y, probs),
        "precision": precision_score(y, flagged),
        "recall": recall_score(y, flagged),
        "f1": f1_score(y, flagged),
    }
    return scores, confusion_matrix(y, flagged).ravel()


def current_models(region: str, model_group: str, stages: list[str]) -> dict:
    """The Active model version in each stage, from the Model Registry. Empty stages are left out."""
    sm = boto3.client("sagemaker", region_name=region)
    found = {}
    for stage in stages:
        results = sm.search(
            Resource="ModelPackage",
            SearchExpression={"Filters": [
                {"Name": "ModelPackageGroupName", "Operator": "Equals", "Value": model_group},
                {"Name": "ModelLifeCycle.Stage", "Operator": "Equals", "Value": stage},
                {"Name": "ModelLifeCycle.StageStatus", "Operator": "Equals", "Value": "Active"},
            ]},
            SortBy="CreationTime", SortOrder="Descending",
        )["Results"]
        if results:
            found[stage] = sm.describe_model_package(
                ModelPackageName=results[0]["ModelPackage"]["ModelPackageArn"])
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--model-group", help="Compare with the models in use in this Model Registry group")
    parser.add_argument("--region")
    parser.add_argument("--compare-stages", help="Comma-separated, e.g. Production,Development")
    args = parser.parse_args()

    model, metadata = load_model(Path(args.model_dir))
    threshold = metadata["threshold"]
    test = pd.read_parquet(args.test)
    scores, (tn, fp, fn, tp) = score(model, metadata, test)

    print(f"Test set: {len(test):,} transactions, {int(test['is_fraud'].sum()):,} fraud, "
          f"threshold {threshold:.4f}\n")
    print(f"{'metric':<12}{'test':>8}{'validation':>12}")
    for name in ("pr_auc", "precision", "recall"):
        print(f"{name:<12}{scores[name]:>8.4f}{metadata['validation'][name]:>12.4f}")
    print(f"{'roc_auc':<12}{scores['roc_auc']:>8.4f}")
    print(f"{'f1':<12}{scores['f1']:>8.4f}\n")
    print(f"Fraud caught:      {tp:>7,} of {tp + fn:,}")
    print(f"Fraud missed:      {fn:>7,}")
    print(f"False alarms:      {fp:>7,}  (genuine transactions flagged)")
    print(f"Correctly passed:  {tn:>7,}\n")

    # The models in use, scored on the same test set
    comparison = {}
    if args.model_group:
        stages = args.compare_stages.split(",")
        for stage, package in current_models(args.region, args.model_group, stages).items():
            old_model, old_metadata = download_model(
                args.region, package["InferenceSpecification"]["Containers"][0]["ModelDataUrl"])
            old_pr_auc = score(old_model, old_metadata, test)[0]["pr_auc"]
            comparison[stage] = {"version": package["ModelPackageVersion"], "pr_auc": float(old_pr_auc),
                                 "difference": float(scores["pr_auc"] - old_pr_auc)}
    beats_current = all(c["difference"] > 0 for c in comparison.values())
    summary = f"Test PR-AUC {scores['pr_auc']:.4f}. " + ("; ".join(
        f"{stage} v{c['version']}: {c['pr_auc']:.4f} ({c['difference']:+.4f})"
        for stage, c in comparison.items()) or "No models in use to compare with") + "."
    print(summary)
    print("Beats every model in use" if beats_current else "Does not beat every model in use")

    # SageMaker Model Registry understands this layout and shows the numbers
    # next to each model version.
    report = {
        "binary_classification_metrics": {
            name: {"value": float(value), "standard_deviation": "NaN"}
            for name, value in scores.items()
        },
        "confusion_matrix": {"true_negative": int(tn), "false_positive": int(fp),
                             "false_negative": int(fn), "true_positive": int(tp)},
        "threshold": threshold,
        "test_rows": len(test),
        "comparison": comparison,
        "beats_current": beats_current,
        "summary": summary,
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(f"\nSaved {out / 'evaluation.json'}")


if __name__ == "__main__":
    main()
