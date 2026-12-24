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
  name               = "${var.name}-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role_lambda.json
}

resource "aws_iam_role_policy_attachment" "lambda_logs" {
  role       = aws_iam_role.lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

data "aws_iam_policy_document" "lambda_start_pipeline" {
  statement {
    actions   = ["sagemaker:StartPipelineExecution"]
    resources = [var.data_pipeline_arn]
  }
}

resource "aws_iam_role_policy" "lambda_start_pipeline" {
  name   = "${var.name}-start-data-pipeline"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda_start_pipeline.json
}

data "archive_file" "start_data_pipeline" {
  type        = "zip"
  source_file = "${path.root}/lambda/start_data_pipeline.py"
  output_path = "${path.root}/lambda/start_data_pipeline.zip"
}

resource "aws_lambda_function" "raw_data" {
  function_name    = "${var.name}-start-data-pipeline"
  role             = aws_iam_role.lambda.arn
  filename         = data.archive_file.start_data_pipeline.output_path
  source_code_hash = data.archive_file.start_data_pipeline.output_base64sha256
  handler          = "start_data_pipeline.handler"
  runtime          = var.runtime
  timeout          = var.timeout

  environment {
    variables = {
      PIPELINE_NAME = var.data_pipeline_name
    }
  }
}

resource "aws_lambda_permission" "allow_bucket" {
  statement_id  = "AllowExecutionFromS3Bucket"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.raw_data.arn
  principal     = "s3.amazonaws.com"
  source_arn    = var.bucket_arn
}

resource "aws_s3_bucket_notification" "raw_data" {
  bucket = var.bucket_name

  lambda_function {
    lambda_function_arn = aws_lambda_function.raw_data.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = var.filter_prefix
    filter_suffix       = var.filter_suffix
  }

  depends_on = [aws_lambda_permission.allow_bucket]
}
