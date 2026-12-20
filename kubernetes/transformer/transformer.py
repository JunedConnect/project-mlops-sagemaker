"""Fraud transformer: sits between the caller and the model.

A request goes: caller -> preprocess -> model -> postprocess -> caller.
KServe calls preprocess and postprocess itself; they are the two steps we write.

preprocess: gets the request ready for the model. Two ways to call it:
  1. Send all 13 model features. They go to the model as they are.
  2. Send only the transaction (cc_num, category, amt, trans_time, merch_lat, merch_long).
     The card's details and history are looked up in the Feature Store by cc_num,
     and the 13 features are worked out from them.

postprocess: turns the model's fraud score into a yes/no answer, using the
model's own threshold (THRESHOLD) instead of sklearn's 0.5.

Settings come from model.yml: CARDS_GROUP, THRESHOLD, and AWS credentials that boto3 finds itself.
https://kserve.github.io/website/docs/model-serving/predictive-inference/transformers/custom-transformer
"""

import argparse
import logging
import os
import sys

import boto3
import pandas as pd
from kserve import Model, ModelServer, model_server
from kserve.errors import InvalidInput

from features import FEATURES, add_transaction_features

CARDS_GROUP = os.environ["CARDS_GROUP"]
THRESHOLD = float(os.environ["THRESHOLD"])

# Our own log lines, kept separate from KServe's
log = logging.getLogger("fraud-transformer")
log.setLevel(logging.INFO)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(asctime)s fraud-transformer %(levelname)s %(message)s"))
log.addHandler(handler)
log.propagate = False

TRANSACTION_FIELDS = {"cc_num", "category", "amt", "trans_time", "merch_lat", "merch_long"}

# Stored card features and the time window each covers, as of the card's last transaction
CARD_WINDOWS = {
    "card_txn_count_1h": pd.Timedelta(hours=1),
    "card_txn_count_24h": pd.Timedelta(hours=24),
    "card_amt_sum_24h": pd.Timedelta(hours=24),
    "card_amt_mean_30d": pd.Timedelta(days=30),
}


class FraudTransformer(Model):
    def __init__(self, name: str):
        """Connects to the Feature Store once, when the container starts."""
        super().__init__(name)
        self.featurestore = boto3.client("sagemaker-featurestore-runtime")
        self.ready = True
        log.info(f"Ready. Cards feature group: {CARDS_GROUP}, fraud cut-off: {THRESHOLD:.1%}")

    def get_card(self, cc_num: int) -> dict:
        """Reads the card's latest record from the online Feature Store."""
        response = self.featurestore.get_record(
            FeatureGroupName=CARDS_GROUP,
            RecordIdentifierValueAsString=str(cc_num),
        )
        if "Record" not in response:
            log.warning(f"Card {cc_num}: not in the Feature Store")
            raise InvalidInput(f"Card {cc_num} is not in the Feature Store")
        return {f["FeatureName"]: f["ValueAsString"] for f in response["Record"]}

    def from_transaction(self, txn: dict) -> dict:
        """Works out the 13 model features from a transaction and its card's record."""
        card = self.get_card(txn["cc_num"])
        when = pd.Timestamp(txn["trans_time"]).tz_localize(None)
        last_seen = pd.Timestamp(card["event_time"]).tz_localize(None)
        if when < last_seen:
            log.warning(f"Card {txn['cc_num']}: rejected, transaction is before the card's last known one")
            raise InvalidInput(
                f"Transaction time {when} is before this card's last known transaction "
                f"({last_seen}); the Feature Store only knows the card as it is now")
        gap = when - last_seen
        log.info(f"Card {txn['cc_num']}: last transaction {last_seen}, this one {when} ({gap} later)")

        # Same function the data pipeline uses
        row = add_transaction_features(pd.DataFrame([{
            "event_time": when,
            "dob": pd.Timestamp(card["dob"]),
            "lat": float(card["lat"]),
            "long": float(card["long"]),
            "merch_lat": float(txn["merch_lat"]),
            "merch_long": float(txn["merch_long"]),
        }])).iloc[0]

        # A window that has fully passed since the last transaction counts as empty.
        # Approximate: transactions from a partly passed window are still counted.
        history, used, expired = {}, [], []
        for name, window in CARD_WINDOWS.items():
            if gap < window:
                history[name] = float(card[name])
                used.append(name)
            else:
                # A mean of nothing is unknown, as in training
                history[name] = None if name == "card_amt_mean_30d" else 0.0
                expired.append(name)
        log.info(f"Card {txn['cc_num']}: stored history used: {', '.join(used) or 'none'}; "
                 f"expired (counted as empty): {', '.join(expired) or 'none'}")

        amt = float(txn["amt"])
        mean_30d = history["card_amt_mean_30d"]
        return {
            "category": txn["category"],
            "amt": amt,
            "city_pop": int(card["city_pop"]),
            "hour": int(row["hour"]),
            "day_of_week": int(row["day_of_week"]),
            "age": int(row["age"]),
            "distance_km": float(row["distance_km"]),
            **history,
            "amt_vs_card_mean_30d": amt / mean_30d if mean_30d else None,
            "secs_since_last_txn": gap.total_seconds(),
        }

    def preprocess(self, payload: dict, headers: dict = None) -> dict:
        """Before the model: turns each request into the 13 features the model needs."""
        instances = []
        for instance in payload["instances"]:
            values = {k: (v[0] if isinstance(v, list) else v) for k, v in instance.items()}
            fields = set(values)
            if fields == set(FEATURES):
                log.info("All 13 features given: no Feature Store lookup")
                features = values
            elif fields == TRANSACTION_FIELDS:
                log.info(f"Transaction only: looking up card {values['cc_num']} in the Feature Store")
                features = self.from_transaction(values)
            else:
                log.warning(f"Rejected: mixed fields {sorted(fields)}")
                raise InvalidInput(
                    "Send either all 13 model features, or only the transaction fields "
                    f"{sorted(TRANSACTION_FIELDS)}. Got: {sorted(fields)}")
            log.info("Sent to model: " + ", ".join(f"{name}={features[name]}" for name in FEATURES))
            # Wrapped in lists again, in the model's column order
            instances.append({name: [features[name]] for name in FEATURES})
        return {"instances": instances}

    def postprocess(self, result: dict, headers: dict = None, response_headers: dict = None) -> dict:
        """After the model: turns each fraud score into a yes/no answer."""
        # With PREDICT_PROBA=true the model returns [P(not fraud), P(fraud)] per instance
        answers = []
        for probabilities in result["predictions"]:
            fraud_probability = probabilities[1]
            is_fraud = fraud_probability >= THRESHOLD
            log.info(f"Result: {'FRAUD' if is_fraud else 'not fraud'} "
                     f"(fraud score {fraud_probability:.1%}, cut-off {THRESHOLD:.1%})")
            answers.append({"fraud": is_fraud, "probability": fraud_probability, "threshold": THRESHOLD})
        return {"predictions": answers}


if __name__ == "__main__":
    # KServe starts the container with --model_name and --predictor_host
    parser = argparse.ArgumentParser(parents=[model_server.parser])
    args, _ = parser.parse_known_args()
    ModelServer().start([FraudTransformer(args.model_name)])
