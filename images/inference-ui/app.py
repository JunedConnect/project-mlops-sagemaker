"""Small web page for sending a transaction to the fraud model and showing the answer.

Two ways to fill in the form:
  - All features: the transaction plus the card's history. The app turns these into the
    13 features the model uses and sends them as they are; no card number needed.
  - Look up card: only the transaction and its card number (cc_num). The KServe
    transformer looks the card up in the online Feature Store and works out the
    13 features.

Either way the request goes through the transformer, which answers with
{"fraud": true/false, "probability": ..., "threshold": ...}.

MODEL_URL is the model's address inside the cluster, set in inference-ui.yml.
"""

import os
from datetime import datetime

import requests
from flask import Flask, jsonify, render_template, request

MODEL_URL = os.environ["MODEL_URL"]

CATEGORIES = [
    "entertainment", "food_dining", "gas_transport", "grocery_net", "grocery_pos",
    "health_fitness", "home", "kids_pets", "misc_net", "misc_pos",
    "personal_care", "shopping_net", "shopping_pos", "travel",
]

app = Flask(__name__)


def full_features(form: dict) -> dict:
    """Build the 13 model features from the "All features" form.

    hour, day_of_week and amt_vs_card_mean_30d are worked out here the same way
    as features.py, so they cannot be typed in wrongly.
    """
    when = datetime.fromisoformat(form["trans_time"])
    amt = float(form["amt"])
    mean_30d = float(form["card_amt_mean_30d"])
    return {
        "category": form["category"],
        "amt": amt,
        "city_pop": int(form["city_pop"]),
        "hour": when.hour,
        "day_of_week": when.weekday(),  # 0 = Monday, as in features.py
        "age": int(form["age"]),
        "distance_km": float(form["distance_km"]),
        "card_txn_count_1h": int(form["card_txn_count_1h"]),
        "card_txn_count_24h": int(form["card_txn_count_24h"]),
        "card_amt_sum_24h": float(form["card_amt_sum_24h"]),
        "card_amt_mean_30d": mean_30d,
        "amt_vs_card_mean_30d": amt / mean_30d,
        "secs_since_last_txn": float(form["mins_since_last_txn"]) * 60,
    }


def lookup_fields(form: dict) -> dict:
    """The transaction and card number, for the transformer to fill in the rest."""
    return {
        "cc_num": int(form["cc_num"]),
        "category": form["category"],
        "amt": float(form["amt"]),
        "trans_time": form["trans_time"],
        "merch_lat": float(form["merch_lat"]),
        "merch_long": float(form["merch_long"]),
    }


@app.route("/")
def index():
    return render_template("index.html", categories=CATEGORIES)


@app.route("/predict", methods=["POST"])
def predict():
    form = request.get_json()
    try:
        values = full_features(form) if form["mode"] == "full" else lookup_fields(form)
        # Each value is wrapped in a list: the model server builds a table from
        # each instance, and that only works with list values.
        instance = {name: [value] for name, value in values.items()}
        response = requests.post(MODEL_URL, json={"instances": [instance]}, timeout=30)
        body = response.json()
        if not response.ok:
            return jsonify(error=body.get("error", response.text))
        return jsonify(result=body["predictions"][0])
    except Exception as e:
        return jsonify(error=str(e))


@app.route("/healthz")
def healthz():
    return "ok"
