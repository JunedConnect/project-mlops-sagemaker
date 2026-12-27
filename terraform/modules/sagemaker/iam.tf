data "aws_region" "current" {}

data "aws_caller_identity" "current" {}

resource "aws_iam_role" "sagemaker" {
  name               = "${var.name}-sagemaker-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role_sagemaker.json
}

data "aws_iam_policy_document" "assume_role_sagemaker" {
  statement {
    actions = [
      "sts:AssumeRole"
    ]

    principals {
      type = "Service"
      identifiers = [
        "sagemaker.amazonaws.com"
      ]
    }
  }
}

data "aws_iam_policy_document" "pipeline_access" {
  statement {
    sid = "UseSageMaker"
    actions = [
      "sagemaker:*"
    ]
    resources = [
      "*"
    ]
  }

  statement {
    sid = "PassOwnRoleToJobs"
    actions = [
      "iam:PassRole"
    ]
    resources = [
      aws_iam_role.sagemaker.arn
    ]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values = [
        "sagemaker.amazonaws.com"
      ]
    }
  }

  statement {
    sid = "JobLogs"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams",
      "logs:GetLogEvents"
    ]
    resources = [
      "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/sagemaker/*"
    ]
  }

  statement {
    sid = "JobMetrics"
    actions = [
      "cloudwatch:PutMetricData"
    ]
    resources = [
      "*"
    ]
  }
}

resource "aws_iam_role_policy" "pipeline_access" {
  name   = "${var.name}-pipeline-access"
  role   = aws_iam_role.sagemaker.id
  policy = data.aws_iam_policy_document.pipeline_access.json
}

data "aws_iam_policy_document" "s3_access" {
  statement {
    sid = "ViewBucket"
    actions = [
      "s3:ListBucket",
      "s3:GetBucketLocation",
      "s3:GetBucketAcl"
    ]
    resources = [
      var.bucket_arn
    ]
  }

  statement {
    sid = "ReadAndWriteFiles"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:PutObjectAcl"
    ]
    resources = [
      "${var.bucket_arn}/*"
    ]
  }
}

resource "aws_iam_role_policy" "s3_access" {
  name   = "${var.name}-s3-access"
  role   = aws_iam_role.sagemaker.id
  policy = data.aws_iam_policy_document.s3_access.json
}

resource "aws_iam_role_policy_attachment" "feature_store_access" {
  role       = aws_iam_role.sagemaker.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSageMakerFeatureStoreAccess"
}
