locals {
  model_features = {
    category             = "String"
    amt                  = "Fractional"
    city_pop             = "Integral"
    hour                 = "Integral"
    day_of_week          = "Integral"
    age                  = "Integral"
    distance_km          = "Fractional"
    card_txn_count_1h    = "Fractional"
    card_txn_count_24h   = "Fractional"
    card_amt_sum_24h     = "Fractional"
    card_amt_mean_30d    = "Fractional"
    amt_vs_card_mean_30d = "Fractional"
    secs_since_last_txn  = "Fractional"
  }

  card_features = {
    dob                = "String"
    city_pop           = "Integral"
    lat                = "Fractional"
    long               = "Fractional"
    card_txn_count_1h  = "Fractional"
    card_txn_count_24h = "Fractional"
    card_amt_sum_24h   = "Fractional"
    card_amt_mean_30d  = "Fractional"
  }
}

resource "aws_sagemaker_domain" "this" {
  domain_name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}"
  auth_mode   = "IAM"
  vpc_id      = module.vpc.vpc_id
  subnet_ids  = [module.vpc.private_subnet_1_id, module.vpc.private_subnet_2_id]

  default_user_settings {
    execution_role    = aws_iam_role.sagemaker.arn
    studio_web_portal = "ENABLED"

    studio_web_portal_settings {}
  }
}

resource "aws_sagemaker_user_profile" "this" {
  domain_id         = aws_sagemaker_domain.this.id
  user_profile_name = var.studio_user_profile_name
}

resource "aws_iam_role" "sagemaker" {
  name               = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-sagemaker-role"
  path               = "/"
  assume_role_policy = data.aws_iam_policy_document.assume_role_sagemaker.json
}

data "aws_iam_policy_document" "assume_role_sagemaker" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy_attachment" "sagemaker_full_access" {
  role       = aws_iam_role.sagemaker.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSageMakerFullAccess"
}

data "aws_iam_policy_document" "s3_access" {
  statement {
    actions   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:GetBucketAcl"]
    resources = [aws_s3_bucket.this.arn]
  }

  statement {
    actions   = ["s3:GetObject", "s3:PutObject", "s3:PutObjectAcl", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.this.arn}/*"]
  }
}

resource "aws_iam_role_policy" "s3_access" {
  name   = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-s3-access"
  role   = aws_iam_role.sagemaker.id
  policy = data.aws_iam_policy_document.s3_access.json
}

resource "aws_iam_role_policy_attachment" "feature_store_access" {
  role       = aws_iam_role.sagemaker.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSageMakerFeatureStoreAccess"
}

resource "aws_sagemaker_model_package_group" "this" {
  model_package_group_name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}"
}

resource "aws_sagemaker_pipeline" "data" {
  pipeline_name         = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-data-pipeline"
  pipeline_display_name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-data-pipeline"
  role_arn              = aws_iam_role.sagemaker.arn

  pipeline_definition = jsonencode({
    Version = "2020-12-01"
    Steps = [{
      Name      = "Placeholder"
      Type      = "Fail"
      Arguments = { ErrorMessage = "Placeholder: run model/pipeline/data_pipeline.py to deploy the real pipeline" }
    }]
  })

  lifecycle {
    ignore_changes = [pipeline_definition]
  }
}

resource "aws_sagemaker_pipeline" "training" {
  pipeline_name         = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-training-pipeline"
  pipeline_display_name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-training-pipeline"
  role_arn              = aws_iam_role.sagemaker.arn

  pipeline_definition = jsonencode({
    Version = "2020-12-01"
    Steps = [{
      Name      = "Placeholder"
      Type      = "Fail"
      Arguments = { ErrorMessage = "Placeholder: run model/pipeline/training_pipeline.py to deploy the real pipeline" }
    }]
  })

  lifecycle {
    ignore_changes = [pipeline_definition]
  }
}

resource "aws_sagemaker_pipeline" "drift_detection" {
  pipeline_name         = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-drift-detection-pipeline"
  pipeline_display_name = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-drift-detection-pipeline"
  role_arn              = aws_iam_role.sagemaker.arn

  pipeline_definition = jsonencode({
    Version = "2020-12-01"
    Steps = [{
      Name      = "Placeholder"
      Type      = "Fail"
      Arguments = { ErrorMessage = "Placeholder: run model/pipeline/drift_detection_pipeline.py to deploy the real pipeline" }
    }]
  })

  lifecycle {
    ignore_changes = [pipeline_definition]
  }
}

resource "aws_sagemaker_feature_group" "transactions" {
  feature_group_name             = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-transactions"
  record_identifier_feature_name = "trans_num"
  event_time_feature_name        = "event_time"
  role_arn                       = aws_iam_role.sagemaker.arn

  feature_definition {
    feature_name = "trans_num"
    feature_type = "String"
  }

  feature_definition {
    feature_name = "cc_num"
    feature_type = "Integral"
  }

  feature_definition {
    feature_name = "event_time"
    feature_type = "String"
  }

  feature_definition {
    feature_name = "is_fraud"
    feature_type = "Integral"
  }

  feature_definition {
    feature_name = "merchant"
    feature_type = "String"
  }

  dynamic "feature_definition" {
    for_each = local.model_features

    content {
      feature_name = feature_definition.key
      feature_type = feature_definition.value
    }
  }

  offline_store_config {
    s3_storage_config {
      s3_uri = "s3://${aws_s3_bucket.this.id}/feature-store"
    }
  }
}

resource "aws_sagemaker_feature_group" "cards" {
  feature_group_name             = "${var.aws_tags["Project"]}-${var.aws_tags["Environment"]}-cards"
  record_identifier_feature_name = "cc_num"
  event_time_feature_name        = "event_time"
  role_arn                       = aws_iam_role.sagemaker.arn

  feature_definition {
    feature_name = "cc_num"
    feature_type = "Integral"
  }

  feature_definition {
    feature_name = "event_time"
    feature_type = "String"
  }

  dynamic "feature_definition" {
    for_each = local.card_features

    content {
      feature_name = feature_definition.key
      feature_type = feature_definition.value
    }
  }

  online_store_config {
    enable_online_store = true
  }
}