output "role_arn" {
  description = "ARN of the SageMaker execution role"
  value       = aws_iam_role.sagemaker.arn
}

output "data_pipeline_name" {
  description = "Name of the data pipeline"
  value       = aws_sagemaker_pipeline.data.pipeline_name
}

output "data_pipeline_arn" {
  description = "ARN of the data pipeline"
  value       = aws_sagemaker_pipeline.data.arn
}

output "training_pipeline_name" {
  description = "Name of the training pipeline"
  value       = aws_sagemaker_pipeline.training.pipeline_name
}

output "model_package_group_name" {
  description = "Name of the model package group"
  value       = aws_sagemaker_model_package_group.this.model_package_group_name
}

output "cards_feature_group_arn" {
  description = "ARN of the cards feature group"
  value       = aws_sagemaker_feature_group.cards.arn
}
