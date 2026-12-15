"""Start the data pipeline when a new raw file lands in S3.

S3 calls this function for each new CSV under dataset/raw/. It starts the
SageMaker data pipeline (Clean -> Ingest) and tells it which file to process
through the pipeline's FileName input: the file's name without the folder and
.csv, e.g. dataset/raw/fraud_dataset_2019_q1.csv -> fraud_dataset_2019_q1.
The pipeline names the clean file after it (dataset/clean/fraud_dataset_2019_q1.parquet).

S3 can occasionally deliver the same event twice. The request token is made
from the file and its S3 sequencer, so a repeated event is ignored by
SageMaker instead of starting a second run for the same file.
"""

import hashlib
import os
import re
from urllib.parse import unquote_plus

import boto3

PIPELINE_NAME = os.environ["PIPELINE_NAME"]
RAW_FOLDER = "dataset/raw/"

sagemaker = boto3.client("sagemaker")


def handler(event, context):
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        # S3 sends the key URL-encoded (spaces as +), so decode it.
        key = unquote_plus(record["s3"]["object"]["key"])
        raw_file = f"s3://{bucket}/{key}"
        file_name = key.removeprefix(RAW_FOLDER).removesuffix(".csv")
        # Shown in the pipeline's list of runs, so you can see which file each run
        # processed. Display names only allow letters, numbers and "-".
        display_name = re.sub(r"[^a-zA-Z0-9]+", "-", file_name).strip("-")[:82]

        token = hashlib.sha256(
            f"{raw_file}/{record['s3']['object']['sequencer']}".encode()).hexdigest()

        response = sagemaker.start_pipeline_execution(
            PipelineName=PIPELINE_NAME,
            PipelineExecutionDisplayName=display_name,
            PipelineParameters=[{"Name": "FileName", "Value": file_name}],
            ClientRequestToken=token,
        )
        print(f"Started {PIPELINE_NAME} for {file_name}: {response['PipelineExecutionArn']}")
