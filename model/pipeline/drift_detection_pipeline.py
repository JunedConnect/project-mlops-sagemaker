"""Deploy the drift detection pipeline: has anything changed since the model was trained?

Two steps, on the AWS scikit-learn image:

    DataPredictionDrift      request logs + the model's train and test sets -> data_prediction_drift.json
        data drift           the features that came in, vs the training data
        prediction drift     the scores the model gave, vs its scores on the test data
    PerformanceConceptDrift  answers.csv + data_prediction_drift.json -> performance_concept_drift.json
        performance          the model's answers, vs what was really fraud
        concept drift        performance dropped although the data did not change

The scripts in src/drift_detection/ explain each check.

The second step needs to know which transactions were really fraud. The replay has those answers
straight away. In a live system they arrive weeks later, so that step would be its own pipeline.

A run takes one parameter:
    ReplayName   the replay to check. Its folder s3://<bucket>/monitoring/<ReplayName>/ has what
                 the steps need from src/drift_detection/replay.py, and the results go there too.

Terraform creates the pipeline with a placeholder and ignores its definition. This script
only DEPLOYS it. Runs are started with the run-drift-detection-pipeline GitHub workflow.

All settings are at the top of this file.

Run from the model/ folder:
    uv run python pipeline/drift_detection_pipeline.py
"""

from pathlib import Path

import boto3
from sagemaker.core import image_uris
from sagemaker.core.processing import ScriptProcessor
from sagemaker.core.shapes import (ProcessingInput, ProcessingOutput,
                                   ProcessingS3Input, ProcessingS3Output)
from sagemaker.core.workflow.functions import Join
from sagemaker.core.workflow.parameters import ParameterString
from sagemaker.core.workflow.pipeline_context import PipelineSession
from sagemaker.mlops.workflow.pipeline import Pipeline
from sagemaker.mlops.workflow.steps import ProcessingStep

# AWS Environment
REGION = "eu-west-2"
PIPELINE_NAME = "mlops-sagemaker-dev-drift-detection-pipeline"
ROLE_ARN = "arn:aws:iam::677276074604:role/mlops-sagemaker-dev-sagemaker-role"
BUCKET = "mlops-sagemaker-dev-677276074604"
PIPELINES_FOLDER = "pipelines"
MONITORING_FOLDER = "s3://mlops-sagemaker-dev-677276074604/monitoring"
LOGS_PREFIX = "logs/model/fraud-model/predictor/"
MODEL_GROUP = "mlops-sagemaker-dev"

# Compute
SKLEARN_VERSION = "1.9-0"
INSTANCE_TYPE = "ml.m5.xlarge"
INSTANCE_COUNT = 1
JOB_PREFIX = "fraud-drift-detection"

# Data drift and prediction drift
PSI_WATCH = 0.1
PSI_DRIFT = 0.25
FLAG_RATE_CHANGE = 2  # drift if the share flagged as fraud doubles or halves

# Performance and concept drift
MAX_PR_AUC_DROP = 0.1  # a bigger drop than this since training counts as dropped

MODEL_DIR = Path(__file__).resolve().parents[1]

# Path inside the SageMaker jobs
PROCESSING = "/opt/ml/processing"


def build_pipeline() -> Pipeline:
    # The SDK uploads the step scripts to s3://<bucket>/<PIPELINES_FOLDER>/<pipeline name>/.
    session = PipelineSession(boto_session=boto3.Session(region_name=REGION),
                              default_bucket=BUCKET, default_bucket_prefix=PIPELINES_FOLDER)
    replay_name = ParameterString(name="ReplayName")

    image = image_uris.retrieve(framework="sklearn", region=REGION,
                                version=SKLEARN_VERSION, instance_type=INSTANCE_TYPE)
    processor = ScriptProcessor(role=ROLE_ARN, image_uri=image, command=["python3"],
                                instance_count=INSTANCE_COUNT, instance_type=INSTANCE_TYPE,
                                base_job_name=JOB_PREFIX, sagemaker_session=session)

    # Both steps read the replay's folder and save their result in it.
    # The last "" ends the path with a slash, so week1 does not also match week10.
    replay_folder = ProcessingInput(input_name="replay", s3_input=ProcessingS3Input(
        s3_uri=Join(on="/", values=[MONITORING_FOLDER, replay_name, ""]),
        local_path=f"{PROCESSING}/replay", s3_data_type="S3Prefix", s3_input_mode="File"))
    result = ProcessingOutput(output_name="result", s3_output=ProcessingS3Output(
        s3_uri=Join(on="/", values=[MONITORING_FOLDER, replay_name]),
        local_path=f"{PROCESSING}/result", s3_upload_mode="EndOfJob"))

    data_prediction = ProcessingStep(name="DataPredictionDrift", step_args=processor.run(
        code=str(MODEL_DIR / "src" / "drift_detection" / "data_prediction_drift.py"),
        inputs=[replay_folder],
        outputs=[result],
        arguments=["--region", REGION,
                   "--bucket", BUCKET,
                   "--logs-prefix", LOGS_PREFIX,
                   "--model-group", MODEL_GROUP,
                   "--replay-dir", f"{PROCESSING}/replay",
                   "--psi-watch", str(PSI_WATCH),
                   "--psi-drift", str(PSI_DRIFT),
                   "--flag-rate-change", str(FLAG_RATE_CHANGE),
                   "--output-dir", f"{PROCESSING}/result"]))

    # It reads the first step's result from the replay's folder, so depends_on makes it wait
    performance_concept = ProcessingStep(name="PerformanceConceptDrift", depends_on=[data_prediction],
                                         step_args=processor.run(
        code=str(MODEL_DIR / "src" / "drift_detection" / "performance_concept_drift.py"),
        inputs=[replay_folder],
        outputs=[result],
        arguments=["--region", REGION,
                   "--model-group", MODEL_GROUP,
                   "--replay-dir", f"{PROCESSING}/replay",
                   "--max-pr-auc-drop", str(MAX_PR_AUC_DROP),
                   "--output-dir", f"{PROCESSING}/result"]))

    return Pipeline(name=PIPELINE_NAME, parameters=[replay_name],
                    steps=[data_prediction, performance_concept], sagemaker_session=session)


def main():
    build_pipeline().upsert(role_arn=ROLE_ARN)
    print(f"Deployed pipeline {PIPELINE_NAME}")


if __name__ == "__main__":
    main()
