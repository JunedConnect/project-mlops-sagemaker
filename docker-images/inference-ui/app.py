"""Small web page for sending a transaction to the fraud model and showing the answer.

Two ways to fill in the form:
  - All features: the transaction plus the card's history. The app turns these into the
    13 features the model uses and sends them as they are; no card number needed.
  - Look up card: only the transaction and its card number (cc_num). The KServe
    transformer looks the card up in the online Feature Store and works out the
    13 features.

Either way the request goes through the transformer, which answers with
{"fraud": true/false, "probability": ..., "threshold": ...}.

Istio also sends a copy of each request to the model in Staging, if there is one (base/router.yml).
Istio throws that answer away, so the shadow's request logger sends it here (base-shadow/model.yml).

MODEL_URL is where payments are sent, set in inference-ui.yml. The labels next to each model
come from KServe's own Ready status, the same one "kubectl get inferenceservice -n model" shows.
"""

import os
import uuid
from datetime import datetime

import requests
from flask import Flask, jsonify, render_template, request

MODEL_URL = os.environ["MODEL_URL"]

KSERVE_API = "https://kubernetes.default.svc/apis/serving.kserve.io/v1beta1/namespaces/model/inferenceservices"
POD_LOGIN = "/var/run/secrets/kubernetes.io/serviceaccount"  # Kubernetes puts the pod's token here

CATEGORIES = [
    "entertainment", "food_dining", "gas_transport", "grocery_net", "grocery_pos",
    "health_fitness", "home", "kids_pets", "misc_net", "misc_pos",
    "personal_care", "shopping_net", "shopping_pos", "travel",
]

# Request ID -> the shadow's answer, None until it arrives. Kept in memory, so this only works with one UI pod.
shadow_answers = {}
MAX_SHADOW_ANSWERS = 100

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

        # KServe's logger uses the Ce-Id header as the ID of the answer it logs
        request_id = str(uuid.uuid4())
        shadow_answers[request_id] = None
        if len(shadow_answers) > MAX_SHADOW_ANSWERS:
            shadow_answers.pop(next(iter(shadow_answers)), None)

        response = requests.post(MODEL_URL, json={"instances": [instance]},
                                 headers={"Ce-Id": request_id}, timeout=30)
        if response.ok:
            return jsonify(result=response.json()["predictions"][0], id=request_id)
        try:
            return jsonify(error=response.json()["error"])  # the transformer's own message
        except (ValueError, KeyError):
            return jsonify(error=f"The Production model did not answer (HTTP {response.status_code}).")
    except (requests.ConnectionError, requests.Timeout):
        return jsonify(error="The Production model did not answer.")
    except Exception as e:
        return jsonify(error=str(e))


def model_status(name: str) -> str:
    try:
        with open(f"{POD_LOGIN}/token") as f:
            token = f.read()
        response = requests.get(f"{KSERVE_API}/{name}", headers={"Authorization": f"Bearer {token}"},
                                verify=f"{POD_LOGIN}/ca.crt", timeout=3)
        if response.status_code == 404:
            return "Not deployed"
        response.raise_for_status()
        conditions = response.json().get("status", {}).get("conditions", [])
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in conditions)
        return "Running" if ready else "Not ready"
    except (OSError, ValueError):  # Kubernetes could not be asked
        return "Unknown"


@app.route("/model-status")
def show_model_status():
    return jsonify(production=model_status("fraud-model"), shadow=model_status("fraud-model-shadow"))


@app.route("/shadow-answers", methods=["POST"])
def save_shadow_answer():
    """Called by the request logger on the shadow's transformer."""
    request_id = request.headers.get("Ce-Id")
    if request_id in shadow_answers:  # ignores anything this page did not send
        answer = request.get_json(force=True)["predictions"][0]
        shadow_answers[request_id] = {
            "fraud": bool(answer["fraud"]),
            "probability": float(answer["probability"]),
            "threshold": float(answer["threshold"]),
        }
    return "ok"


@app.route("/shadow-answers/<request_id>")
def get_shadow_answer(request_id):
    return jsonify(result=shadow_answers.get(request_id))


@app.route("/healthz")
def healthz():
    return "ok"
