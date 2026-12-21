"""Model Registry stages: which model version is in use in which stage.

Each stage (Development, Staging, Production) has one Active version at a time.
When a new version becomes Active in a stage, the one that was Active there keeps
its stage and gets the status Archived. Versions that never beat the models in
use are registered with the status Rejected.

Used by the training pipeline after it registers a new Active Development model,
to archive the previous one. It runs as a Processing Job:
    python stages.py --region eu-west-2 --model-group mlops-sagemaker-dev \
        --model-arn <new version ARN> --stage Development
"""

import argparse

import boto3

ACTIVE = "Active"
ARCHIVED = "Archived"


def active_in_stage(sm, model_group: str, stage: str) -> list[dict]:
    """Active versions in a stage, newest first (normally just one)."""
    results = sm.search(
        Resource="ModelPackage",
        SearchExpression={"Filters": [
            {"Name": "ModelPackageGroupName", "Operator": "Equals", "Value": model_group},
            {"Name": "ModelLifeCycle.Stage", "Operator": "Equals", "Value": stage},
            {"Name": "ModelLifeCycle.StageStatus", "Operator": "Equals", "Value": ACTIVE},
        ]},
        SortBy="CreationTime", SortOrder="Descending",
    )["Results"]
    return [r["ModelPackage"] for r in results]


def archive_previous(sm, model_group: str, model_arn: str, stage: str):
    """Archive every Active version in the stage except the new one."""
    version = model_arn.rsplit("/", 1)[1]
    for old in active_in_stage(sm, model_group, stage):
        if old["ModelPackageArn"] != model_arn:
            sm.update_model_package(ModelPackageArn=old["ModelPackageArn"], ModelLifeCycle={
                "Stage": stage, "StageStatus": ARCHIVED,
                "StageDescription": f"Replaced by version {version}"})
            print(f"Version {old['ModelPackageVersion']}: {stage} {ACTIVE} -> {ARCHIVED}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True)
    parser.add_argument("--model-group", required=True)
    parser.add_argument("--model-arn", required=True)
    parser.add_argument("--stage", required=True)
    args = parser.parse_args()
    archive_previous(boto3.client("sagemaker", region_name=args.region),
                     args.model_group, args.model_arn, args.stage)


if __name__ == "__main__":
    main()
