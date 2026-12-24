# output "cert_manager_role_arn" {
#   description = "ARN of the cert-manager IAM role"
#   value       = module.podidentity.cert_manager_role_arn
# }

# output "external_dns_role_arn" {
#   description = "ARN of the external-dns IAM role"
#   value       = module.podidentity.external_dns_role_arn
# }

output "sagemaker_role_arn" {
  description = "ARN of the SageMaker execution role"
  value       = module.sagemaker.role_arn
}

output "bucket_name" {
  description = "Name of the project S3 bucket"
  value       = module.s3.name
}

output "data_pipeline_name" {
  description = "Name of the SageMaker data pipeline"
  value       = module.sagemaker.data_pipeline_name
}

output "training_pipeline_name" {
  description = "Name of the SageMaker training pipeline"
  value       = module.sagemaker.training_pipeline_name
}

output "model_package_group_name" {
  description = "Name of the SageMaker model package group"
  value       = module.sagemaker.model_package_group_name
}
