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
  domain_name = var.name
  auth_mode   = var.auth_mode
  vpc_id      = var.vpc_id
  subnet_ids  = var.subnet_ids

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

resource "aws_sagemaker_model_package_group" "this" {
  model_package_group_name = var.name
}

resource "aws_sagemaker_pipeline" "data" {
  pipeline_name         = "${var.name}-data-pipeline"
  pipeline_display_name = "${var.name}-data-pipeline"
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
  pipeline_name         = "${var.name}-training-pipeline"
  pipeline_display_name = "${var.name}-training-pipeline"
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
  pipeline_name         = "${var.name}-drift-detection-pipeline"
  pipeline_display_name = "${var.name}-drift-detection-pipeline"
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
  feature_group_name             = "${var.name}-transactions"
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
      s3_uri = "s3://${var.bucket_name}/feature-store"
    }
  }
}

resource "aws_sagemaker_feature_group" "cards" {
  feature_group_name             = "${var.name}-cards"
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
