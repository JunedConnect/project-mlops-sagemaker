"""Tests for the drift detection pipeline: data_prediction_drift.py and performance_concept_drift.py.

They check that:
- small differences do not count as drift, but larger amounts, different categories and missing values do
- flagging a lot more or a lot fewer payments than before counts as prediction drift
- concept drift is only likely if performance dropped and the payments still look the same
"""

import json
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

import data_prediction_drift
import performance_concept_drift
from data_prediction_drift import psi

# 5,000 made-up amounts (mostly small, a few large) and a fraud score from 0 to 1 for each
AMOUNTS = pd.Series(np.random.default_rng(42).lognormal(3, 1, 5000))
SCORES = AMOUNTS.rank(pct=True)


def test_normal_differences_are_not_drift():
    assert psi(AMOUNTS[:2500], AMOUNTS[2500:]) < 0.1


def test_different_categories_are_drift():
    old = pd.Series(["grocery"] * 80 + ["travel"] * 20)
    new = pd.Series(["grocery"] * 20 + ["travel"] * 80)
    assert psi(old, new) > 0.25


def test_missing_values_are_drift():
    half_missing = AMOUNTS.where(AMOUNTS.index % 2 == 0)
    assert psi(AMOUNTS, half_missing) > 0.25


@pytest.mark.parametrize("new_amounts, new_scores, data_drift, prediction_drift", [
    (AMOUNTS, SCORES, False, False),
    (AMOUNTS * 3, SCORES, True, False),
    (AMOUNTS, SCORES.where(SCORES < 0.97, 1), False, True),
    (AMOUNTS, SCORES.where(SCORES < 0.99, 0.98), False, True),
], ids=["nothing changed", "amounts x3", "flags 3% instead of 1%", "flags none"])
def test_data_and_prediction_drift(run, monkeypatch, tmp_path, new_amounts, new_scores, data_drift, prediction_drift):
    model = Mock()
    model.predict_proba.return_value = np.column_stack([1 - SCORES, SCORES])
    metadata = {"features": ["amt"], "threshold": 0.99}
    old_payments, new_payments = pd.DataFrame({"amt": AMOUNTS}), pd.DataFrame({"amt": new_amounts})
    monkeypatch.setattr(data_prediction_drift, "read_logs", lambda *args: (new_payments, new_scores, "1"))
    monkeypatch.setattr(data_prediction_drift, "load_reference",
                        lambda *args: (model, metadata, old_payments, old_payments))
    (tmp_path / "batch.json").write_text('{"from": "2019-04-01", "to": "2019-04-08"}')

    run(data_prediction_drift, region="eu-west-2", bucket="bucket", logs_prefix="logs/", model_group="models",
        batch_dir=tmp_path, psi_watch=0.1, psi_drift=0.25, flag_rate_change=2, output_dir=tmp_path)

    report = json.loads((tmp_path / "data_prediction_drift.json").read_text())
    assert report["data_drift"]["drift"] == data_drift
    assert report["prediction_drift"]["drift"] == prediction_drift


@pytest.mark.parametrize("still_right, data_drift, concept_drift", [
    (True, False, "no"),
    (True, True, "no"),
    (False, True, "can't tell"),
    (False, False, "likely"),
])
def test_concept_drift(run, monkeypatch, tmp_path, still_right, data_drift, concept_drift):
    scores = [0.1, 0.2, 0.8, 0.9] if still_right else [0.9, 0.8, 0.2, 0.1]
    answers = pd.DataFrame({"is_fraud": [0, 0, 1, 1], "probability": scores})
    answers["fraud"] = answers["probability"] > 0.5
    answers.to_csv(tmp_path / "answers.csv")
    (tmp_path / "data_prediction_drift.json").write_text(
        json.dumps({"model_version": "1", "data_drift": {"drift": data_drift}}))
    monkeypatch.setattr(performance_concept_drift, "training_scores",
                        lambda *args: {"pr_auc": 1, "precision": 1, "recall": 1})

    run(performance_concept_drift, region="eu-west-2", model_group="models", batch_dir=tmp_path,
        max_pr_auc_drop=0.1, output_dir=tmp_path)

    report = json.loads((tmp_path / "performance_concept_drift.json").read_text())
    assert report["concept_drift"] == concept_drift
