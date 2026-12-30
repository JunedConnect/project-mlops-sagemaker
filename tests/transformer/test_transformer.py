"""Tests for the transformer: docker-images/transformer/transformer.py.

They check that:
- the card is looked up, and the 13 features are sent to the model in the right order
- a card's history is not used once it is too old
- unknown cards, dates before the card's last payment and requests with the wrong fields are rejected
- the score chosen during training decides what counts as fraud

The Feature Store here is made up and only knows one card, so nothing is read from AWS.
"""

import os

import boto3
import pytest

# transformer.py needs these as soon as it is imported
os.environ["CARDS_GROUP"] = "cards"
os.environ["THRESHOLD"] = "0.5"
from features import FEATURES
from kserve.errors import InvalidInput
from transformer import FraudTransformer

CARD = {
    "cc_num": "1234", "event_time": "2019-06-30T12:00:00Z", "dob": "1980-01-01", "city_pop": "1000",
    "lat": "51.5", "long": "-0.1", "card_txn_count_1h": "2", "card_txn_count_24h": "3",
    "card_amt_sum_24h": "60", "card_amt_mean_30d": "20",
}
PAYMENT = {
    "cc_num": 1234, "category": "grocery_pos", "amt": 100, "trans_time": "2019-06-30T12:30",
    "merch_lat": 51.5, "merch_long": -0.1,
}


class FeatureStore:
    def get_record(self, FeatureGroupName, RecordIdentifierValueAsString):
        if RecordIdentifierValueAsString != CARD["cc_num"]:
            return {}
        return {"Record": [{"FeatureName": name, "ValueAsString": value} for name, value in CARD.items()]}


boto3.client = lambda service: FeatureStore()
transformer = FraudTransformer("fraud-model")


def get_features(**changes):
    """The 13 features the transformer works out for PAYMENT, with any changes made to it."""
    request = transformer.preprocess({"instances": [{**PAYMENT, **changes}]})
    return {name: value[0] for name, value in request["instances"][0].items()}


def test_card_is_looked_up():
    features = get_features()
    assert list(features) == FEATURES
    assert features["card_amt_sum_24h"] == 60
    assert features["amt_vs_card_mean_30d"] == 5  # 100 is 5 times the card's average of 20
    assert features["secs_since_last_txn"] == 30 * 60
    assert features["distance_km"] == 0


def test_old_history_is_not_used():
    two_days_later = get_features(trans_time="2019-07-02T12:00")
    assert two_days_later["card_txn_count_24h"] == 0
    assert two_days_later["card_amt_mean_30d"] == 20

    two_months_later = get_features(trans_time="2019-08-30T12:00")
    assert two_months_later["card_amt_mean_30d"] is None


def test_all_13_features_are_sent_as_they_are():
    request = {"instances": [{name: [1] for name in FEATURES}]}
    assert transformer.preprocess(request) == request


@pytest.mark.parametrize("change, message", [
    ({"cc_num": 9999}, "not in the Feature Store"),
    ({"trans_time": "2019-06-30T11:00"}, "before this card's last known transaction"),
    ({"age": 40}, "Send either all 13 model features"),
])
def test_bad_payments_are_rejected(change, message):
    with pytest.raises(InvalidInput) as error:
        get_features(**change)
    assert message in str(error.value)


def test_threshold_decides_what_is_fraud():
    result = transformer.postprocess({"predictions": [[0.51, 0.49], [0.5, 0.5], [0.1, 0.9]]})
    assert [answer["fraud"] for answer in result["predictions"]] == [False, True, True]
