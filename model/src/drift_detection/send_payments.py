"""Send past transactions to the model, so the request logger records them for the drift checks.

Sends days the model has not seen (e.g. a week of 2019 Q3 for a model trained up to 2019 Q2),
cleaned and turned into the 13 features by the data pipeline's own code (clean.py, features.py).
Sending all 13 means the transformer skips the Feature Store, which only knows each card as of
the last ingested file.

--input        raw CSV with the days to send, from dataset/split/ (or a manipulated copy, see below)
--history      raw CSV of the quarter before. Only read for the card features that look back
               30 days, nothing from it is sent.
--start        first day to send
--batch-name   a new name for this batch of payments, which becomes its results folder in S3. Use
               <year>_<quarter>_<week>, plus what you changed if it is a manipulated copy,
               e.g. 2019_q3_week1 or 2019_q3_week1_amt_x3

Everything else is a setting at the top of this file.

The results go to s3://<bucket>/monitoring/<batch name>/, where the drift detection pipeline finds them:
    answers.csv  each transaction's real is_fraud and the model's answer
    batch.json   when the batch was sent, so the right logs are read

Uploading uses your normal AWS login, like ingest.py.

To test that the checks notice drift, change a copy of the raw CSV by hand and send that:
- Only use a quarter that is not in the Feature Store yet, so the model has not learned from it.
- Save the copy in dataset/drift_detection_manipulated/. Never upload it to dataset/raw/ in S3,
  or the data pipeline puts it in the Feature Store.
- Data drift: change the transactions, e.g. every amt x3.
- Concept drift: change only is_fraud, e.g. move it to small payments.

On kind, change MODEL_URL below, then open a way in to the model and keep it running:
    INGRESS_GATEWAY_SERVICE=$(kubectl get svc --namespace istio-system --selector="app=istio-ingressgateway" --output jsonpath='{.items[0].metadata.name}')
    kubectl port-forward --namespace istio-system svc/${INGRESS_GATEWAY_SERVICE} 8081:80

Run from the model/ folder:
    uv run python src/drift_detection/send_payments.py \
        --input ../dataset/split/fraud_dataset_2019_q3.csv \
        --history ../dataset/split/fraud_dataset_2019_q2.csv \
        --start 2019-07-01 --batch-name 2019_q3_week1
"""

import argparse
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pandas as pd

# clean.py and features.py live in src/data/, next to this folder
sys.path.append(str(Path(__file__).resolve().parent.parent / "data"))
from clean import clean
from features import FEATURES, LOOKBACK, add_card_features, add_transaction_features

# The Istio ingress gateway on EKS. The address only finds the load balancer, MODEL_HOST is what picks the model.
# On kind, use http://localhost:8081 instead and leave the rest as it is.
MODEL_URL = "http://fraud.lab.juned.co.uk/v1/models/fraud-model:predict"
MODEL_HOST = "fraud-model.model.example.com"

BUCKET = "mlops-sagemaker-dev-677276074604"
DAYS = 7     # use whole weeks, or day_of_week shows up as drift
WORKERS = 16  # requests sent at the same time

# The logger writes to S3 in batches (batchInterval in model.yml), so the last logs land a little after the last request
LOG_DELAY = timedelta(minutes=2)


def build_features(source: Path, history: Path, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """The transactions from start to end, with their 13 features."""
    df = clean([history, source])
    df = df[(df["event_time"] >= start - LOOKBACK) & (df["event_time"] < end)].copy()

    df = add_transaction_features(df)
    df = add_card_features(df)

    df = df[df["event_time"] >= start]
    return df.sort_values(["event_time", "trans_num"]).reset_index(drop=True)


def send(instance: dict) -> dict:
    """One transaction to the model. Returns its answer: fraud, probability, threshold."""
    request = urllib.request.Request(
        MODEL_URL,
        data=json.dumps({"instances": [instance]}).encode(),
        headers={"Host": MODEL_HOST, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)["predictions"][0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Raw CSV file with the days to send.")
    parser.add_argument("--history", required=True, help="Raw CSV file of the quarter before --input.")
    parser.add_argument("--start", required=True, help="First day to send, e.g. 2019-07-01.")
    parser.add_argument("--batch-name", required=True, help="A new name for this batch of payments, e.g. 2019_q3_week1.")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9_]+", args.batch_name):
        raise ValueError("--batch-name can only have lowercase letters, numbers and _")
    # Checked before sending: a reused name would mix this batch's results with an older one's
    s3 = boto3.client("s3")
    folder = f"monitoring/{args.batch_name}/"
    if s3.list_objects_v2(Bucket=BUCKET, Prefix=folder).get("KeyCount"):
        raise ValueError(f"s3://{BUCKET}/{folder} already exists, pick another --batch-name")

    start = pd.Timestamp(args.start)
    end = start + timedelta(days=DAYS)
    df = build_features(Path(args.input), Path(args.history), start, end)
    if df.empty:
        raise ValueError(f"No transactions between {start.date()} and {end.date()} in {args.input}")
    last_day = (end - timedelta(days=1)).date()
    print(f"Sending:      {start.date()} to {last_day} from {Path(args.input).name} "
          f"({len(df):,} transactions, {df['is_fraud'].sum():,} fraud)")
    print(f"History only: {(start - LOOKBACK).date()} to {(start - timedelta(days=1)).date()} (not sent)")

    # Through JSON so numpy types become plain numbers and empty values become null
    instances = [{name: [value] for name, value in row.items()}
                 for row in json.loads(df[FEATURES].to_json(orient="records"))]

    log_from = datetime.now(timezone.utc)
    began = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        answers = list(pool.map(send, instances))
    log_to = datetime.now(timezone.utc) + LOG_DELAY

    results = df[["trans_num", "event_time", "is_fraud"]].copy()
    results["probability"] = [a["probability"] for a in answers]
    results["fraud"] = [a["fraud"] for a in answers]
    s3.put_object(Bucket=BUCKET, Key=f"{folder}answers.csv", Body=results.to_csv(index=False).encode())
    s3.put_object(Bucket=BUCKET, Key=f"{folder}batch.json",
                  Body=json.dumps({"from": log_from.isoformat(), "to": log_to.isoformat()}).encode())

    print(f"Sent {len(answers):,} requests in {time.time() - began:.0f}s. "
          f"Flagged as fraud: {results['fraud'].mean():.2%}, actual fraud: {results['is_fraud'].mean():.2%}")
    print(f"Saved to s3://{BUCKET}/{folder}")
    print("Next: run the run-drift-detection-pipeline GitHub workflow")


if __name__ == "__main__":
    main()
