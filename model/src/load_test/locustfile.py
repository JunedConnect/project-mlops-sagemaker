"""Load test for the model: sends more and more payments per second to find where it slows down.

It sends plain payments, like a real customer's, and the transformer looks up each card in the Feature Store.

--input        raw CSV with the payments to pick from, from dataset/split/. It has to be from after the last
               quarter in the Feature Store, or the payments are rejected as too old.

Don't run it at the same time as send_payments.py, or its requests end up in that batch's logs.

Run from the model/ folder, then open http://localhost:8089:
    uv run --with locust==2.48.0 locust -f src/load_test/locustfile.py --web-host localhost \
        --input ../dataset/split/fraud_dataset_2019_q2.csv
"""

import random

import pandas as pd
from locust import HttpUser, constant_throughput, events, task

# The address only finds the load balancer, MODEL_HOST is what picks the model
MODEL_URL = "http://fraud.lab.juned.co.uk/v1/models/fraud-model:predict"
MODEL_HOST = "fraud-model.model.example.com"

# The 6 things the transformer needs to know about a payment
COLUMNS = ["cc_num", "category", "amt", "trans_date_trans_time", "merch_lat", "merch_long"]
PAYMENTS = []


@events.init_command_line_parser.add_listener
def add_input(parser):
    parser.add_argument("--input", required=True, include_in_web_ui=False, help="Raw CSV file with the payments to send.")


@events.init.add_listener
def load_payments(environment, **kwargs):
    df = pd.read_csv(environment.parsed_options.input, usecols=COLUMNS)
    PAYMENTS.extend(df.rename(columns={"trans_date_trans_time": "trans_time"}).to_dict("records"))


class Customer(HttpUser):
    host = MODEL_URL
    wait_time = constant_throughput(1)  # one payment a second each, so 50 users is about 50 a second

    @task
    def pay(self):
        payment = random.choice(PAYMENTS)
        self.client.post("", json={"instances": [payment]}, headers={"Host": MODEL_HOST}, name="payment")
