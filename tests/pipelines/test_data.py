"""Tests for the data pipeline: clean.py, features.py and ingest.py.

They check that:
- names, addresses and duplicate payments are removed
- bad data stops the pipeline, e.g. a missing value, an amount of zero or an impossible location
- the features are worked out correctly, and only use payments that the card made earlier
- payments that are already in the Feature Store are skipped
"""

import pandas as pd
import pytest

import ingest
from clean import clean
from features import add_card_features, add_transaction_features

# A payment as it looks in the raw CSV: a card from London, used in Paris on a Monday
PAYMENT = {
    "trans_num": "a1", "trans_date_trans_time": "2019-01-07 10:00:00", "cc_num": 1234, "merchant": "fraud_Shop",
    "category": "grocery_pos", "amt": 20.0, "lat": 51.5074, "long": -0.1278, "merch_lat": 48.8566,
    "merch_long": 2.3522, "city_pop": 1000, "dob": "1980-01-01", "is_fraud": 0, "first": "Sam", "street": "1 High St",
}


def clean_payments(folder, *payments):
    pd.DataFrame(payments).to_csv(folder / "raw.csv", index=False)
    return clean([folder / "raw.csv"])


def test_names_and_addresses_are_removed(tmp_path):
    df = clean_payments(tmp_path, PAYMENT)
    assert "first" not in df and "street" not in df


def test_duplicates_are_removed(tmp_path):
    df = clean_payments(tmp_path, PAYMENT, PAYMENT, {**PAYMENT, "trans_num": "a2"})
    assert list(df["trans_num"]) == ["a1", "a2"]


@pytest.mark.parametrize("column, bad_value, message", [
    ("category", None, "missing values"),
    ("amt", 0, "zero or negative"),
    ("merch_lat", 95, "impossible values"),
    ("is_fraud", 2, "other than 0 and 1"),
])
def test_bad_data_stops_the_pipeline(tmp_path, column, bad_value, message):
    with pytest.raises(ValueError, match=message):
        clean_payments(tmp_path, {**PAYMENT, column: bad_value})


def test_features_from_the_payment(tmp_path):
    payment = add_transaction_features(clean_payments(tmp_path, PAYMENT)).iloc[0]
    assert payment["hour"] == 10
    assert payment["day_of_week"] == 0
    assert payment["age"] == 39
    assert payment["distance_km"] == pytest.approx(344, abs=1)


def test_card_features_only_use_earlier_payments():
    df = pd.DataFrame([
        ("a1", 1, "2019-01-01 10:00", 10),
        ("a2", 1, "2019-01-01 10:30", 30),
        ("a3", 1, "2019-01-01 15:00", 80),
        ("b1", 2, "2019-01-01 10:15", 500),  # a different card
    ], columns=["trans_num", "cc_num", "event_time", "amt"])
    df["event_time"] = pd.to_datetime(df["event_time"])
    df = add_card_features(df).set_index("trans_num")

    first = df.loc["a1"]
    assert first["card_txn_count_24h"] == 0
    assert pd.isna(first["card_amt_mean_30d"])

    last = df.loc["a3"]
    assert last["card_txn_count_1h"] == 0
    assert last["card_txn_count_24h"] == 2
    assert last["card_amt_sum_24h"] == 40
    assert last["amt_vs_card_mean_30d"] == 4  # 80 is 4 times the average of 10 and 30
    assert last["secs_since_last_txn"] == 4.5 * 60 * 60


def test_payments_already_in_the_store_are_skipped(run, aws, tmp_path):
    # Two payments are uploaded, but the store already has the first one
    df = clean_payments(tmp_path, PAYMENT,
                        {**PAYMENT, "trans_num": "a2", "trans_date_trans_time": "2019-01-07 10:30:00"})
    df.to_parquet(tmp_path / "clean.parquet")
    folder = tmp_path / "store" / "year=2019" / "month=01"
    folder.mkdir(parents=True)
    pd.DataFrame([{"trans_num": "a1", "cc_num": 1234, "event_time": "2019-01-07T10:00:00Z", "amt": 20.0,
                   "write_time": 1, "is_deleted": False}]).to_parquet(folder / "a1.parquet")

    run(ingest, input=tmp_path / "clean.parquet", offline_store=tmp_path / "store", region="eu-west-2",
        transactions_group="transactions", cards_group="cards", workers=1)

    written = {"transactions": [], "cards": []}
    for call in aws.put_record.call_args_list:
        record = {f["FeatureName"]: f["ValueAsString"] for f in call.kwargs["Record"]}
        written[call.kwargs["FeatureGroupName"]].append(record)

    assert [payment["trans_num"] for payment in written["transactions"]] == ["a2"]
    assert written["transactions"][0]["card_txn_count_1h"] == "1.0"  # the payment before it
    assert written["cards"][0]["card_txn_count_1h"] == "2.0"  # both, ready for the card's next payment
