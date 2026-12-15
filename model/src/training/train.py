"""Train the fraud model.

1. Learn from the train set.
2. Use the validation set to choose the fraud threshold (the probability
   above which a transaction is flagged).
3. Save the model and a small metadata file.

The test set is NOT used here. evaluate.py scores it once, at the end.

Works locally and as a SageMaker Training Job. Every argument is required:
in SageMaker, pipeline/training_pipeline.py passes them all as hyperparameters.

Run from the model/ folder:
    uv run python src/training/train.py --train ../dataset/splits/train.parquet \
        --validation ../dataset/splits/validation.parquet --model-dir artifacts \
        --learning-rate 0.1 --max-iter 300 --max-leaf-nodes 31 --l2-regularization 10.0
"""

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, precision_recall_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OrdinalEncoder

# The 13 inputs the model uses, in this exact order. Serving must send them
# in the same order. IDs, event_time and is_fraud are deliberately left out.
# src/data/features.py has an identical copy (the data pipeline cannot import
# from here); if you change one, change the other.
FEATURES = [
    "category",                                     # text, encoded below
    "amt", "city_pop",
    "hour", "day_of_week", "age", "distance_km",
    "card_txn_count_1h", "card_txn_count_24h", "card_amt_sum_24h",
    "card_amt_mean_30d", "amt_vs_card_mean_30d", "secs_since_last_txn",
]
LABEL = "is_fraud"


def load(path: str):
    """Return X (the features) and y (the answer). Path can be a file or a folder."""
    df = pd.read_parquet(path)
    return df[FEATURES], df[LABEL]


def build_model(args) -> Pipeline:
    """The model is a two-step pipeline, saved as one object.

    Step 1 turns the text column 'category' into numbers, because the model
    only understands numbers. Keeping this inside the saved model means
    serving can send the raw category text and get the same conversion.
    Step 2 is the gradient-boosted trees model itself.
    """
    encode = ColumnTransformer(
        [("category", OrdinalEncoder(handle_unknown="use_encoded_value",
                                     unknown_value=-1), [0])],
        remainder="passthrough",   # the other 12 columns go through unchanged
    )
    trees = HistGradientBoostingClassifier(
        learning_rate=args.learning_rate,
        max_iter=args.max_iter,
        max_leaf_nodes=args.max_leaf_nodes,
        # Limits how big each tree's correction can be. Without it, small groups
        # that are almost all fraud get huge corrections, probabilities get stuck
        # at exactly 0 or 1, and training goes unstable (the error goes UP).
        l2_regularization=args.l2_regularization,
        # Always build max_iter trees. The automatic stopping uses a random
        # (not time-based) slice of the training data, so we control it ourselves.
        early_stopping=False,
        categorical_features=[0],  # column 0 (category) is a category, not a quantity
        random_state=42,
    )
    return Pipeline([("encode", encode), ("trees", trees)])


def choose_threshold(y_true, probs):
    """Pick the threshold with the best balance of precision and recall (F1)."""
    precision, recall, thresholds = precision_recall_curve(y_true, probs)
    f1 = 2 * precision * recall / np.clip(precision + recall, 1e-9, None)
    best = int(np.argmax(f1[:-1]))   # the last point has no threshold
    return float(thresholds[best]), float(precision[best]), float(recall[best])


def main():
    parser = argparse.ArgumentParser()
    # Where the data is and where the model goes.
    parser.add_argument("--train", required=True)
    parser.add_argument("--validation", required=True)
    parser.add_argument("--model-dir", required=True)
    # Hyperparameters: settings you choose, not learned from the data.
    parser.add_argument("--learning-rate", type=float, required=True)
    parser.add_argument("--max-iter", type=int, required=True)
    parser.add_argument("--max-leaf-nodes", type=int, required=True)
    parser.add_argument("--l2-regularization", type=float, required=True)
    args = parser.parse_args()

    X_train, y_train = load(args.train)
    X_val, y_val = load(args.validation)
    print(f"Train: {len(X_train):,} rows, {int(y_train.sum()):,} fraud | "
          f"Validation: {len(X_val):,} rows, {int(y_val.sum()):,} fraud")

    start = time.time()
    model = build_model(args).fit(X_train, y_train)
    print(f"Trained in {time.time() - start:.0f}s")

    # The model outputs a fraud probability (0 to 1) for each transaction.
    val_probs = model.predict_proba(X_val)[:, 1]
    pr_auc = average_precision_score(y_val, val_probs)
    threshold, precision, recall = choose_threshold(y_val, val_probs)

    # "name: value" lines, so SageMaker can pick the metrics out of the logs.
    print(f"validation_pr_auc: {pr_auc:.4f}")
    print(f"validation_precision: {precision:.4f}")
    print(f"validation_recall: {recall:.4f}")
    print(f"threshold: {threshold:.4f}")

    out = Path(args.model_dir)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, out / "model.joblib")
    metadata = {
        "features": FEATURES,
        "threshold": threshold,
        "validation": {"pr_auc": pr_auc, "precision": precision, "recall": recall},
        "hyperparameters": {"learning_rate": args.learning_rate,
                            "max_iter": args.max_iter,
                            "max_leaf_nodes": args.max_leaf_nodes,
                            "l2_regularization": args.l2_regularization},
        "sklearn_version": sklearn.__version__,  # serving must use the same version
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
    print(f"Saved model.joblib and metadata.json to {out}/")


if __name__ == "__main__":
    main()
