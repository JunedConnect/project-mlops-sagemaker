# output "cert_manager_role_arn" {
#   description = "ARN of the cert-manager IAM role"
#   value       = module.podidentity.cert_manager_role_arn
# }

# output "external_dns_role_arn" {
#   description = "ARN of the external-dns IAM role"
#   value       = module.podidentity.external_dns_role_arn
# }

# output "external_secrets_role_arn" {
#   description = "ARN of the external-secrets IAM role"
#   value       = module.podidentity.external_secrets_role_arn
# }

output "sagemaker_role_arn" {
  description = "ARN of the SageMaker execution role"
  value       = aws_iam_role.sagemaker.arn
}

output "bucket_name" {
  description = "Name of the project S3 bucket"
  value       = aws_s3_bucket.this.id
}

output "data_pipeline_name" {
  description = "Name of the SageMaker data pipeline"
  value       = aws_sagemaker_pipeline.data.pipeline_name
}

output "training_pipeline_name" {
  description = "Name of the SageMaker training pipeline"
  value       = aws_sagemaker_pipeline.training.pipeline_name
}

output "model_package_group_name" {
  description = "Name of the SageMaker model package group"
  value       = aws_sagemaker_model_package_group.this.model_package_group_name
}
