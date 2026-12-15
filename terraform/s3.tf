data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "this" {
  bucket = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-${data.aws_caller_identity.current.account_id}"
}
resource "aws_s3_bucket_ownership_controls" "this" {
  bucket = aws_s3_bucket.this.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}
resource "aws_s3_bucket_public_access_block" "this" {
  bucket = aws_s3_bucket.this.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
resource "aws_s3_bucket_versioning" "this" {
  bucket = aws_s3_bucket.this.id

  versioning_configuration {
    status = "Enabled"
  }
}
data "aws_iam_policy_document" "this_tls_only" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.this.arn, "${aws_s3_bucket.this.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "this" {
  bucket = aws_s3_bucket.this.id
  policy = data.aws_iam_policy_document.this_tls_only.json

  depends_on = [aws_s3_bucket_public_access_block.this]
}


###

data "aws_iam_policy_document" "assume_role_lambda" {
  statement {
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }

    actions = ["sts:AssumeRole"]
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role_lambda.json
}

resource "aws_iam_role_policy_attachment" "lambda_logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "lambda_start_pipeline" {
  statement {
    actions   = ["sagemaker:StartPipelineExecution"]
    resources = ["arn:aws:sagemaker:eu-west-2:${data.aws_caller_identity.current.account_id}:pipeline/${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-data"]
  }
}

resource "aws_iam_role_policy" "lambda_start_pipeline" {
  name   = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-start-data-pipeline"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda_start_pipeline.json
}

data "archive_file" "start_data_pipeline" {
  type        = "zip"
  source_file = "${path.module}/lambda/start_data_pipeline.py"
  output_path = "${path.module}/lambda/start_data_pipeline.zip"
}

resource "aws_lambda_function" "raw_data" {
  function_name    = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-start-data-pipeline"
  role             = aws_iam_role.lambda.arn
  filename         = data.archive_file.start_data_pipeline.output_path
  source_code_hash = data.archive_file.start_data_pipeline.output_base64sha256
  handler          = "start_data_pipeline.handler"
  runtime          = "python3.13"
  timeout          = 30

  environment {
    variables = {
      PIPELINE_NAME = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-data"
    }
  }
}

resource "aws_lambda_permission" "allow_bucket" {
  statement_id  = "AllowExecutionFromS3Bucket"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.raw_data.arn
  principal     = "s3.amazonaws.com"
  source_arn    = aws_s3_bucket.this.arn
}

resource "aws_s3_bucket_notification" "raw_data" {
  bucket = aws_s3_bucket.this.id

  lambda_function {
    lambda_function_arn = aws_lambda_function.raw_data.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "dataset/raw/"
    filter_suffix       = ".csv"
  }

  depends_on = [aws_lambda_permission.allow_bucket]
}
