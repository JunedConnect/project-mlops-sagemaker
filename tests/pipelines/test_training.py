"""Tests for the training pipeline: load_features.py, prepare_data.py, train.py, evaluate.py and stages.py.

They check that:
- the list of features is the same in features.py and train.py, as each file has its own copy
- only the most recent 3 months of payments are used
- the payments are split by time, so the model is tested on newer ones than it learned from
- a small model can be trained, saved and scored
- a new model has to beat both the Production and Development models, and the same score is not enough
- only the old Development model is archived, not the new one
"""

import json

import pandas as pd
import pytest

import evaluate
import features
import load_features
import stages
import train
from prepare_data import find_cutoffs, split


def test_both_feature_lists_match():
    assert train.FEATURES == features.FEATURES


def test_only_the_newest_3_months_are_loaded(run, tmp_path):
    df = pd.DataFrame([
        ("too old", "2019-01-01T00:00:00Z", 10, 1, False),
        ("newest", "2019-06-01T00:00:00Z", 10, 1, False),
        ("deleted", "2019-05-01T00:00:00Z", 10, 1, True),
        ("written twice", "2019-05-01T00:00:00Z", 10, 1, False),
        ("written twice", "2019-05-01T00:00:00Z", 20, 2, False),
    ], columns=["trans_num", "event_time", "amt", "write_time", "is_deleted"])
    df["api_invocation_time"] = df["write_time"]
    df.to_parquet(tmp_path / "store.parquet")

    run(load_features, input=tmp_path / "store.parquet", output=tmp_path / "features.parquet", history_months=3)

    loaded = pd.read_parquet(tmp_path / "features.parquet")
    assert list(loaded["trans_num"]) == ["written twice", "newest"]
    assert loaded["amt"][0] == 20  # the latest one is kept


def test_data_is_split_by_time():
    df = pd.DataFrame({"event_time": pd.date_range("2019-01-01", periods=100)})
    parts = split(df, *find_cutoffs(df["event_time"], 0.7, 0.2))
    assert [len(part) for part in parts.values()] == [70, 20, 10]
    assert parts["train"]["event_time"].max() < parts["validation"]["event_time"].min()
    assert parts["validation"]["event_time"].max() < parts["test"]["event_time"].min()


def test_a_model_can_be_trained_and_scored(run, tmp_path):
    # Easy to learn: every payment of 150 or more is fraud
    df = pd.DataFrame({name: [0] * 200 for name in train.FEATURES})
    df["category"] = "travel"
    df["amt"] = range(200)
    df["is_fraud"] = (df["amt"] >= 150).astype(int)
    data = tmp_path / "payments.parquet"
    df.to_parquet(data)

    run(train, train=data, validation=data, model_dir=tmp_path,
        learning_rate=0.1, max_iter=20, max_leaf_nodes=31, l2_regularization=10)
    run(evaluate, test=data, model_dir=tmp_path, output_dir=tmp_path)

    report = json.loads((tmp_path / "evaluation.json").read_text())
    scores = report["binary_classification_metrics"]
    assert scores["pr_auc"]["value"] == scores["precision"]["value"] == scores["recall"]["value"] == 1
    assert 0 < report["threshold"] < 1


@pytest.mark.parametrize("new, current, better", [
    (0.90, {"Production": 0.85, "Development": 0.80}, True),
    (0.90, {"Production": 0.85, "Development": 0.95}, False),
    (0.90, {"Production": 0.90}, False),
    (0.90, {}, True),
], ids=["beats both", "beats only one", "same score", "first model"])
def test_new_model_has_to_beat_the_current_ones(run, monkeypatch, tmp_path, new, current, better):
    # Each model here is just its PR-AUC score, so nothing is trained or downloaded
    metadata = {"threshold": 0.5, "validation": {"pr_auc": new, "precision": 1, "recall": 1}}
    packages = {stage: {"ModelPackageVersion": 1, "InferenceSpecification": {"Containers": [{"ModelDataUrl": stage}]}}
                for stage in current}
    monkeypatch.setattr(evaluate, "load_model", lambda folder: (new, metadata))
    monkeypatch.setattr(evaluate, "current_models", lambda *args: packages)
    monkeypatch.setattr(evaluate, "download_model", lambda region, stage: (current[stage], metadata))
    monkeypatch.setattr(evaluate, "score", lambda pr_auc, *args: (
        {"pr_auc": pr_auc, "roc_auc": 1, "precision": 1, "recall": 1, "f1": 1}, (1, 0, 0, 1)))
    pd.DataFrame({"is_fraud": [0, 1]}).to_parquet(tmp_path / "test.parquet")

    run(evaluate, test=tmp_path / "test.parquet", model_dir=tmp_path, output_dir=tmp_path,
        model_group="models", region="eu-west-2", compare_stages="Production,Development")

    assert json.loads((tmp_path / "evaluation.json").read_text())["beats_current"] == better


def test_only_the_old_model_is_archived(run, aws):
    aws.search.return_value = {"Results": [
        {"ModelPackage": {"ModelPackageArn": "models/5", "ModelPackageVersion": 5}},
        {"ModelPackage": {"ModelPackageArn": "models/4", "ModelPackageVersion": 4}},
    ]}

    run(stages, region="eu-west-2", model_group="models", model_arn="models/5", stage="Development")

    aws.update_model_package.assert_called_once()
    change = aws.update_model_package.call_args.kwargs
    assert change["ModelPackageArn"] == "models/4"
    assert change["ModelLifeCycle"]["StageStatus"] == "Archived"
