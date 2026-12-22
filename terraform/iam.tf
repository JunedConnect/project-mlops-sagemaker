data "aws_region" "current" {}

resource "aws_iam_user" "kind" {
  name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-kind"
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
    resources = ["arn:aws:sagemaker:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:model-package/${aws_sagemaker_model_package_group.this.model_package_group_name}/*"]
  }

  statement {
    sid       = "ListModelFiles"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.this.arn]
  }

  statement {
    sid       = "DownloadModelFiles"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.this.arn}/pipelines/${aws_sagemaker_pipeline.training.pipeline_name}/runs/*"]
  }

  statement {
    sid       = "WriteInferenceLogs"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this.arn}/logs/*"]
  }

  statement {
    sid       = "ReadCardFeatures"
    actions   = ["sagemaker:GetRecord"]
    resources = [aws_sagemaker_feature_group.cards.arn]
  }
}

resource "aws_iam_user_policy" "kind" {
  name   = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-kind"
  user   = aws_iam_user.kind.name
  policy = data.aws_iam_policy_document.kind.json
}
