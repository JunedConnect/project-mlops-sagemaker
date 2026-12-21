"""Model Registry stages: which model version is in which stage.

Each stage (Development, Staging, Production) holds one version at a time.
Moving a version into a stage archives the version that was there: to
Archived-Production if it was in Production, to Archived-NonProd otherwise.

Used by the training pipeline after it registers a new Development model, to
archive the previous one. It runs as a Processing Job:
    python stages.py --region eu-west-2 --model-group mlops-sagemaker-dev \
        --model-arn <new version ARN> --stage Development
"""

import argparse

import boto3

ACTIVE = "Active"
ARCHIVED = "Archived"
ARCHIVE_PRODUCTION = "Archived-Production"
ARCHIVE_NON_PROD = "Archived-NonProd"


def in_stage(sm, model_group: str, stage: str) -> list[dict]:
    """Versions in a stage, newest first (normally just one)."""
    results = sm.search(
        Resource="ModelPackage",
        SearchExpression={"Filters": [
            {"Name": "ModelPackageGroupName", "Operator": "Equals", "Value": model_group},
            {"Name": "ModelLifeCycle.Stage", "Operator": "Equals", "Value": stage},
        ]},
        SortBy="CreationTime", SortOrder="Descending",
    )["Results"]
    return [r["ModelPackage"] for r in results]


def move(sm, model_group: str, model_arn: str, stage: str, description: str | None = None):
    """Put a version in a stage and archive the version that was there before."""
    version = model_arn.rsplit("/", 1)[1]
    archive_stage = ARCHIVE_PRODUCTION if stage == "Production" else ARCHIVE_NON_PROD
    for old in in_stage(sm, model_group, stage):
        if old["ModelPackageArn"] != model_arn:
            sm.update_model_package(ModelPackageArn=old["ModelPackageArn"], ModelLifeCycle={
                "Stage": archive_stage, "StageStatus": ARCHIVED,
                "StageDescription": f"Replaced in {stage} by version {version}"})
            print(f"Version {old['ModelPackageVersion']}: {stage} -> {archive_stage}")

    # The training pipeline registers the new version straight into its stage, so it may already be there
    current = sm.describe_model_package(ModelPackageName=model_arn).get("ModelLifeCycle", {})
    if current.get("Stage") != stage:
        life_cycle = {"Stage": stage, "StageStatus": ACTIVE}
        if description:
            life_cycle["StageDescription"] = description
        sm.update_model_package(ModelPackageArn=model_arn, ModelLifeCycle=life_cycle)
        print(f"Version {version}: {current.get('Stage', 'no stage')} -> {stage}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True)
    parser.add_argument("--model-group", required=True)
    parser.add_argument("--model-arn", required=True)
    parser.add_argument("--stage", required=True)
    args = parser.parse_args()
    move(boto3.client("sagemaker", region_name=args.region), args.model_group, args.model_arn, args.stage)


if __name__ == "__main__":
    main()
