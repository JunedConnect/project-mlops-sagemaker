"""Deploy the data pipeline: raw data -> clean data -> feature store.

Steps (each one runs a script in src/data/ on the AWS scikit-learn image):

    Clean   (Processing)  the raw CSV given in RawFile -> dataset/clean/transactions.parquet
    Ingest  (Processing)  dataset/clean/transactions.parquet -> features -> feature store
                          (reads 30 days of history from the offline store,
                           writes only NEW transactions to the offline store and
                           each changed card's latest state to the online store)

Ingest only starts if Clean succeeded, so bad raw data never reaches the
feature store.

This script only DEPLOYS the pipeline (sends the steps and the scripts to
AWS). It does not run it. Runs are started by the Lambda function in
terraform/lambda/ whenever a new file lands in dataset/raw/, and it passes that file
in as RawFile. RawFile has no default, so a run cannot start without one.

To start a run by hand instead:
    aws sagemaker start-pipeline-execution --pipeline-name mlops-sagemaker-dev-data \
        --pipeline-parameters Name=RawFile,Value=s3://<bucket>/dataset/raw/<file>.csv

All settings are at the top of this file. Nothing has a default: every value
is passed explicitly to the scripts in src/data/.

Run from the model/ folder:
    uv run python pipeline/data_pipeline.py
"""

from pathlib import Path

import boto3
from sagemaker.core import image_uris
from sagemaker.core.processing import FrameworkProcessor, ScriptProcessor
from sagemaker.core.shapes import (ProcessingInput, ProcessingOutput,
                                   ProcessingS3Input, ProcessingS3Output)
from sagemaker.core.workflow.parameters import ParameterString
from sagemaker.core.workflow.pipeline_context import PipelineSession
from sagemaker.mlops.workflow.pipeline import Pipeline
from sagemaker.mlops.workflow.steps import ProcessingStep

# AWS Environment
REGION = "eu-west-2"
PIPELINE_NAME = "mlops-sagemaker-dev-data"
ROLE_ARN = "arn:aws:iam::677276074604:role/mlops-sagemaker-dev-sagemaker-role"
BUCKET = "mlops-sagemaker-dev-677276074604"
CLEAN_FOLDER = "s3://mlops-sagemaker-dev-677276074604/dataset/clean"
TRANSACTIONS_GROUP = "mlops-sagemaker-dev-transactions"
CARDS_GROUP = "mlops-sagemaker-dev-cards"

# Compute
SKLEARN_VERSION = "1.9-0"
INSTANCE_TYPE = "ml.m5.xlarge"
INSTANCE_COUNT = 1
JOB_PREFIX = "fraud-data"

# Ingest
SAMPLE_CARDS = 5
INGEST_WORKERS = 32

MODEL_DIR = Path(__file__).resolve().parents[1]

# Paths inside the SageMaker jobs
PROCESSING = "/opt/ml/processing"


def s3_input(name: str, s3_uri, local_folder: str) -> ProcessingInput:
    return ProcessingInput(input_name=name, s3_input=ProcessingS3Input(
        s3_uri=s3_uri, local_path=f"{PROCESSING}/{local_folder}",
        s3_data_type="S3Prefix", s3_input_mode="File"))


def s3_output(name: str, s3_uri) -> ProcessingOutput:
    return ProcessingOutput(output_name=name, s3_output=ProcessingS3Output(
        s3_uri=s3_uri, local_path=f"{PROCESSING}/{name}", s3_upload_mode="EndOfJob"))


def build_pipeline() -> Pipeline:
    session = PipelineSession(boto_session=boto3.Session(region_name=REGION),
                              default_bucket=BUCKET)
    # Which raw file to clean, given when a run starts (by the Lambda function).
    raw_file = ParameterString(name="RawFile")

    image = image_uris.retrieve(framework="sklearn", region=REGION,
                                version=SKLEARN_VERSION, instance_type=INSTANCE_TYPE)

    # Clean: clean.py needs nothing else, so it goes up on its own.
    clean_processor = ScriptProcessor(role=ROLE_ARN, image_uri=image, command=["python3"],
                                      instance_count=INSTANCE_COUNT, instance_type=INSTANCE_TYPE,
                                      base_job_name=f"{JOB_PREFIX}-clean", sagemaker_session=session)
    clean = ProcessingStep(name="Clean", step_args=clean_processor.run(
        code=str(MODEL_DIR / "src" / "data" / "clean.py"),
        inputs=[s3_input("raw", raw_file, "raw")],
        outputs=[s3_output("clean", CLEAN_FOLDER)],
        arguments=["--input", f"{PROCESSING}/raw",
                   "--output", f"{PROCESSING}/clean/transactions.parquet"]))
    clean_uri = clean.properties.ProcessingOutputConfig.Outputs["clean"].S3Output.S3Uri

    # Ingest: ingest.py imports features.py, so the whole src/data/ folder goes up.
    ingest_processor = FrameworkProcessor(role=ROLE_ARN, image_uri=image, command=["python3"],
                                          instance_count=INSTANCE_COUNT, instance_type=INSTANCE_TYPE,
                                          base_job_name=f"{JOB_PREFIX}-ingest", sagemaker_session=session)
    # Ingest reads earlier transactions from the offline store. AWS picks the
    # store's S3 folder when the feature group is created, so look it up.
    store_uri = boto3.client("sagemaker", region_name=REGION).describe_feature_group(
        FeatureGroupName=TRANSACTIONS_GROUP)["OfflineStoreConfig"]["S3StorageConfig"]["ResolvedOutputS3Uri"]
    ingest = ProcessingStep(name="Ingest", step_args=ingest_processor.run(
        code="ingest.py",
        source_dir=str(MODEL_DIR / "src" / "data"),
        inputs=[s3_input("clean", clean_uri, "clean")],
        arguments=["--input", f"{PROCESSING}/clean/transactions.parquet",
                   "--offline-store", store_uri,
                   "--region", REGION,
                   "--transactions-group", TRANSACTIONS_GROUP,
                   "--cards-group", CARDS_GROUP,
                   "--sample-cards", str(SAMPLE_CARDS),
                   "--workers", str(INGEST_WORKERS)]))

    return Pipeline(name=PIPELINE_NAME, parameters=[raw_file], steps=[clean, ingest],
                    sagemaker_session=session)


def main():
    build_pipeline().upsert(role_arn=ROLE_ARN)
    print(f"Deployed pipeline {PIPELINE_NAME}")


if __name__ == "__main__":
    main()
