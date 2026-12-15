"""Score the trained model on the test set, once.

The test set has not influenced any decision so far (not training, not the
threshold, not the hyperparameters), so this is the honest estimate of how
the model will do on new transactions.

Inputs:  model.joblib + metadata.json (from train.py), test.parquet
Output:  evaluation.json, which the SageMaker Pipeline will read to decide
         whether the model is good enough to register.

Works locally and as a SageMaker Processing Job. In SageMaker the model
arrives zipped as model.tar.gz, so it is unpacked first.

Run from the model/ folder:
    uv run python src/training/evaluate.py --test ../dataset/splits/test.parquet \
        --model-dir artifacts --output-dir artifacts
"""

import argparse
import json
import tarfile
from pathlib import Path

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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    model, metadata = load_model(Path(args.model_dir))
    features, threshold = metadata["features"], metadata["threshold"]

    # Same columns, same order as training. is_fraud is kept aside for marking.
    test = pd.read_parquet(args.test)
    X, y = test[features], test["is_fraud"]

    # The model only sees X. y is used afterwards to check its answers.
    probs = model.predict_proba(X)[:, 1]
    flagged = (probs >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(y, flagged).ravel()
    scores = {
        "pr_auc": average_precision_score(y, probs),
        "roc_auc": roc_auc_score(y, probs),
        "precision": precision_score(y, flagged),
        "recall": recall_score(y, flagged),
        "f1": f1_score(y, flagged),
    }

    print(f"Test set: {len(test):,} transactions, {int(y.sum()):,} fraud, "
          f"threshold {threshold:.4f}\n")
    print(f"{'metric':<12}{'test':>8}{'validation':>12}")
    for name in ("pr_auc", "precision", "recall"):
        print(f"{name:<12}{scores[name]:>8.4f}{metadata['validation'][name]:>12.4f}")
    print(f"{'roc_auc':<12}{scores['roc_auc']:>8.4f}")
    print(f"{'f1':<12}{scores['f1']:>8.4f}\n")
    print(f"Fraud caught:      {tp:>7,} of {tp + fn:,}")
    print(f"Fraud missed:      {fn:>7,}")
    print(f"False alarms:      {fp:>7,}  (genuine transactions flagged)")
    print(f"Correctly passed:  {tn:>7,}")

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
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps(report, indent=2))
    print(f"\nSaved {out / 'evaluation.json'}")


if __name__ == "__main__":
    main()
