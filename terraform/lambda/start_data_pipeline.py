"""Start the data pipeline when a new raw file lands in S3.

S3 calls this function for each new CSV under dataset/raw/. It starts the
SageMaker data pipeline (Clean -> Ingest) and tells it which file to process
through the pipeline's RawFile input.

S3 can occasionally deliver the same event twice. The request token is made
from the file and its S3 sequencer, so a repeated event is ignored by
SageMaker instead of starting a second run for the same file.
"""

import hashlib
import os
from urllib.parse import unquote_plus

import boto3

PIPELINE_NAME = os.environ["PIPELINE_NAME"]

sagemaker = boto3.client("sagemaker")


def handler(event, context):
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        # S3 sends the key URL-encoded (spaces as +), so decode it.
        key = unquote_plus(record["s3"]["object"]["key"])
        raw_file = f"s3://{bucket}/{key}"

        token = hashlib.sha256(
            f"{raw_file}/{record['s3']['object']['sequencer']}".encode()).hexdigest()

        response = sagemaker.start_pipeline_execution(
            PipelineName=PIPELINE_NAME,
            PipelineParameters=[{"Name": "RawFile", "Value": raw_file}],
            ClientRequestToken=token,
        )
        print(f"Started {PIPELINE_NAME} for {raw_file}: {response['PipelineExecutionArn']}")
