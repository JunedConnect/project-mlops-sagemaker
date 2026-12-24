data "aws_region" "current" {}

data "aws_caller_identity" "current" {}

resource "aws_iam_user" "kind" {
  name = "${var.name}-kind"
}

data "aws_iam_policy_document" "kind" {
  statement {
    sid       = "FindModelVersions"
    actions   = ["sagemaker:Search"]
    resources = ["*"]
  }

  statement {
    sid       = "ReadModelVersion"
    actions   = ["sagemaker:DescribeModelPackage"]
    resources = ["arn:aws:sagemaker:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:model-package/${var.model_package_group_name}/*"]
  }

  statement {
    sid       = "ListModelFiles"
    actions   = ["s3:ListBucket"]
    resources = [var.bucket_arn]
  }

  statement {
    sid       = "DownloadModelFiles"
    actions   = ["s3:GetObject"]
    resources = ["${var.bucket_arn}/pipelines/${var.training_pipeline_name}/runs/*"]
  }

  statement {
    sid       = "WriteInferenceLogs"
    actions   = ["s3:PutObject"]
    resources = ["${var.bucket_arn}/logs/*"]
  }

  statement {
    sid       = "ReadCardFeatures"
    actions   = ["sagemaker:GetRecord"]
    resources = [var.cards_feature_group_arn]
  }
}

resource "aws_iam_user_policy" "kind" {
  name   = "${var.name}-kind"
  user   = aws_iam_user.kind.name
  policy = data.aws_iam_policy_document.kind.json
}
