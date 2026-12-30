"""Deploy the training pipeline.

Steps (each one runs a script on the AWS scikit-learn image):

    Load      (Processing)  offline feature store -> features.parquet
    Prepare   (Processing)  features.parquet   -> train / validation / test
    Train     (Training)    train + validation -> model.tar.gz
    Evaluate  (Processing)  new model + models in use, same test -> evaluation.json
    CheckPrAuc              pr_auc >= MIN_PR_AUC ?
        no  -> Fail                 the run stops and says why
        yes -> CheckBeatsCurrent    better than the Production and Development models?
            yes -> RegisterDevelopment   new version: Development, Active
                   ArchivePrevious       old Development version: Active -> Archived
            no  -> RegisterRejected      new version: Development, Rejected (kept, so it can still be tried)

Terraform creates the pipeline with a placeholder and ignores its definition.
This script only DEPLOYS it: it sends the scripts and the definition to AWS
(upsert). It does not run it. GitHub Actions deploys it whenever the code
changes, and starts runs separately (the run-training-pipeline workflow), the same
way the Lambda starts the data pipeline:
    aws sagemaker start-pipeline-execution --pipeline-name mlops-sagemaker-dev-training-pipeline

All settings are at the top of this file. Nothing has a default: every value
is passed explicitly to the scripts in src/training/.

Training reads the features the data pipeline (pipeline/data_pipeline.py) wrote
to the offline feature store, so a run needs the data pipeline to have run at
least once, and about 15 minutes for AWS to write the offline files.

Run from the model/ folder:
    uv run python pipeline/training_pipeline.py
"""

import os
from pathlib import Path

import boto3
from sagemaker.core import image_uris
from sagemaker.core.model_metrics import MetricsSource, ModelMetrics
from sagemaker.core.processing import ScriptProcessor
from sagemaker.core.shapes import (OutputDataConfig, ProcessingInput,
                                   ProcessingOutput, ProcessingS3Input,
                                   ProcessingS3Output)
from sagemaker.core.training.configs import Compute, InputData, SourceCode
from sagemaker.core.shapes import ModelLifeCycle
from sagemaker.core.workflow.conditions import (ConditionEquals,
                                                ConditionGreaterThanOrEqualTo)
from sagemaker.core.workflow.execution_variables import ExecutionVariables
from sagemaker.core.workflow.functions import Join, JsonGet
from sagemaker.core.workflow.pipeline_context import PipelineSession
from sagemaker.core.workflow.properties import PropertyFile
from sagemaker.mlops.workflow.condition_step import ConditionStep
from sagemaker.mlops.workflow.fail_step import FailStep
from sagemaker.mlops.workflow.model_step import ModelStep
from sagemaker.mlops.workflow.pipeline import Pipeline
from sagemaker.mlops.workflow.steps import ProcessingStep, TrainingStep
from sagemaker.serve.model_builder import ModelBuilder
from sagemaker.train.model_trainer import ModelTrainer

# AWS Environment
REGION = "eu-west-2"
PIPELINE_NAME = "mlops-sagemaker-dev-training-pipeline"
ROLE_ARN = "arn:aws:iam::677276074604:role/mlops-sagemaker-dev-sagemaker-role"
BUCKET = "mlops-sagemaker-dev-677276074604"
PIPELINES_FOLDER = "pipelines"
MODEL_GROUP = "mlops-sagemaker-dev"
TRANSACTIONS_GROUP = "mlops-sagemaker-dev-transactions"

# Turns off the SDK's role check, as it asks for permissions this pipeline does not use
os.environ["SAGEMAKER_VALIDATE_ROLE"] = "false"

# Compute
SKLEARN_VERSION = "1.9-0"
INSTANCE_TYPE = "ml.m5.xlarge"
INSTANCE_COUNT = 1
JOB_PREFIX = "fraud"

# Data and training
HISTORY_MONTHS = 3
TRAIN_SHARE = 0.7
VAL_SHARE = 0.2
HYPERPARAMETERS = {
    "learning-rate": 0.1,
    "max-iter": 300,
    "max-leaf-nodes": 31,
    "l2-regularization": 10.0,
}

# Registration
MIN_PR_AUC = 0.8
CONTENT_TYPES = ["application/json"]
COMPARE_STAGES = ["Production", "Development"]
NEW_MODEL_STAGE = "Development"
ACTIVE_STATUS = "Active"
REJECTED_STATUS = "Rejected"

MODEL_DIR = Path(__file__).resolve().parents[1]

# Paths inside the SageMaker jobs
PROCESSING = "/opt/ml/processing"
TRAINING_DATA = "/opt/ml/input/data"
TRAINING_MODEL = "/opt/ml/model"


def run_folder(name: str) -> Join:
    """s3://<bucket>/pipelines/<pipeline name>/runs/<run id>/<name>, so every run keeps its own files."""
    return Join(on="/", values=["s3:/", BUCKET, PIPELINES_FOLDER, PIPELINE_NAME, "runs",
                                ExecutionVariables.PIPELINE_EXECUTION_ID, name])


def s3_input(name: str, s3_uri, local_folder: str) -> ProcessingInput:
    return ProcessingInput(input_name=name, s3_input=ProcessingS3Input(
        s3_uri=s3_uri, local_path=f"{PROCESSING}/{local_folder}",
        s3_data_type="S3Prefix", s3_input_mode="File"))


def s3_output(name: str, s3_uri) -> ProcessingOutput:
    return ProcessingOutput(output_name=name, s3_output=ProcessingS3Output(
        s3_uri=s3_uri, local_path=f"{PROCESSING}/{name}", s3_upload_mode="EndOfJob"))


def build_pipeline() -> Pipeline:
    # The SDK uploads the step scripts to s3://<bucket>/<PIPELINES_FOLDER>/<pipeline name>/.
    session = PipelineSession(boto_session=boto3.Session(region_name=REGION),
                              default_bucket=BUCKET, default_bucket_prefix=PIPELINES_FOLDER)
    image = image_uris.retrieve(framework="sklearn", region=REGION,
                                version=SKLEARN_VERSION, instance_type=INSTANCE_TYPE)

    processor = ScriptProcessor(role=ROLE_ARN, image_uri=image, command=["python3"],
                                instance_count=INSTANCE_COUNT, instance_type=INSTANCE_TYPE,
                                base_job_name=JOB_PREFIX, sagemaker_session=session)

    # Load from the offline feature store. AWS picks the store's S3 folder when the
    # feature group is created, so look it up rather than typing it in.
    store_uri = boto3.client("sagemaker", region_name=REGION).describe_feature_group(
        FeatureGroupName=TRANSACTIONS_GROUP)["OfflineStoreConfig"]["S3StorageConfig"]["ResolvedOutputS3Uri"]
    load = ProcessingStep(name="Load", step_args=processor.run(
        code=str(MODEL_DIR / "src" / "training" / "load_features.py"),
        inputs=[s3_input("store", store_uri, "store")],
        outputs=[s3_output("features", run_folder("features"))],
        arguments=["--input", f"{PROCESSING}/store",
                   "--output", f"{PROCESSING}/features/features.parquet",
                   "--history-months", str(HISTORY_MONTHS)]))
    features_uri = load.properties.ProcessingOutputConfig.Outputs["features"].S3Output.S3Uri

    # Split by time
    prepare = ProcessingStep(name="Prepare", step_args=processor.run(
        code=str(MODEL_DIR / "src" / "training" / "prepare_data.py"),
        inputs=[s3_input("features", features_uri, "features")],
        outputs=[s3_output("splits", run_folder("splits"))],
        arguments=["--input", f"{PROCESSING}/features/features.parquet",
                   "--output-dir", f"{PROCESSING}/splits",
                   "--train-share", str(TRAIN_SHARE),
                   "--val-share", str(VAL_SHARE)]))
    splits_uri = prepare.properties.ProcessingOutputConfig.Outputs["splits"].S3Output.S3Uri

    def split_file(name: str) -> Join:
        return Join(on="/", values=[splits_uri, f"{name}.parquet"])

    # Train
    trainer = ModelTrainer(
        training_image=image,
        source_code=SourceCode(source_dir=str(MODEL_DIR / "src" / "training"), entry_script="train.py"),
        compute=Compute(instance_type=INSTANCE_TYPE, instance_count=INSTANCE_COUNT),
        output_data_config=OutputDataConfig(s3_output_path=run_folder("model")),
        hyperparameters={"train": f"{TRAINING_DATA}/train",
                         "validation": f"{TRAINING_DATA}/validation",
                         "model-dir": TRAINING_MODEL,
                         **HYPERPARAMETERS},
        role=ROLE_ARN,
        base_job_name=f"{JOB_PREFIX}-train",
        input_s3_key_prefix=f"{PIPELINE_NAME}/code",
        sagemaker_session=session,
    )
    train = TrainingStep(name="Train", step_args=trainer.train(input_data_config=[
        InputData(channel_name="train", data_source=split_file("train")),
        InputData(channel_name="validation", data_source=split_file("validation")),
    ]))
    model_uri = train.properties.ModelArtifacts.S3ModelArtifacts

    # Evaluate on the test set, next to the models in use
    evaluation_file = PropertyFile(name="Evaluation", output_name="evaluation",
                                   path="evaluation.json")
    evaluate = ProcessingStep(name="Evaluate", property_files=[evaluation_file],
                              step_args=processor.run(
        code=str(MODEL_DIR / "src" / "training" / "evaluate.py"),
        inputs=[s3_input("model", model_uri, "model"),
                s3_input("test", split_file("test"), "test")],
        outputs=[s3_output("evaluation", run_folder("evaluation"))],
        arguments=["--model-dir", f"{PROCESSING}/model",
                   "--test", f"{PROCESSING}/test/test.parquet",
                   "--output-dir", f"{PROCESSING}/evaluation",
                   "--model-group", MODEL_GROUP,
                   "--region", REGION,
                   "--compare-stages", ",".join(COMPARE_STAGES)]))
    evaluation_uri = evaluate.properties.ProcessingOutputConfig.Outputs["evaluation"].S3Output.S3Uri
    summary = JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="summary")

    def register(name: str, stage: str, status: str) -> ModelStep:
        model = ModelBuilder(s3_model_data_url=model_uri, image_uri=image,
                             role_arn=ROLE_ARN, sagemaker_session=session)
        return ModelStep(name=name, step_args=model.register(
            model_package_group_name=MODEL_GROUP,
            content_types=CONTENT_TYPES, response_types=CONTENT_TYPES,
            model_metrics=ModelMetrics(model_statistics=MetricsSource(
                s3_uri=Join(on="/", values=[evaluation_uri, "evaluation.json"]),
                content_type="application/json")),
            model_life_cycle=ModelLifeCycle(stage=stage, stage_status=status, stage_description=summary),
        ))

    # Better than the models in use: into Development, and the old Development version is archived
    register_development = register("RegisterDevelopment", NEW_MODEL_STAGE, ACTIVE_STATUS)
    archive_previous = ProcessingStep(name="ArchivePrevious", step_args=processor.run(
        code=str(MODEL_DIR / "src" / "training" / "stages.py"),
        arguments=["--region", REGION,
                   "--model-group", MODEL_GROUP,
                   "--model-arn", register_development.properties.ModelPackageArn,
                   "--stage", NEW_MODEL_STAGE]))

    # Not better: kept in the registry as Rejected
    register_rejected = register("RegisterRejected", NEW_MODEL_STAGE, REJECTED_STATUS)

    beats_current = JsonGet(step_name=evaluate.name, property_file=evaluation_file, json_path="beats_current")
    check_current = ConditionStep(name="CheckBeatsCurrent",
                                  conditions=[ConditionEquals(left=beats_current, right=True)],
                                  if_steps=[register_development, archive_previous],
                                  else_steps=[register_rejected])

    # Below the minimum: fail
    pr_auc = JsonGet(step_name=evaluate.name, property_file=evaluation_file,
                     json_path="binary_classification_metrics.pr_auc.value")
    # The score goes into the message, so the run's failure reason shows it.
    fail = FailStep(name="PrAucTooLow",
                    error_message=Join(on="", values=["Test PR-AUC ", pr_auc,
                                                      f" is below {MIN_PR_AUC}; model not registered"]))

    check = ConditionStep(name="CheckPrAuc",
                          conditions=[ConditionGreaterThanOrEqualTo(left=pr_auc, right=MIN_PR_AUC)],
                          if_steps=[check_current], else_steps=[fail])

    return Pipeline(name=PIPELINE_NAME,
                    steps=[load, prepare, train, evaluate, check],
                    sagemaker_session=session)


def main():
    build_pipeline().upsert(role_arn=ROLE_ARN)
    print(f"Deployed pipeline {PIPELINE_NAME}")


if __name__ == "__main__":
    main()
