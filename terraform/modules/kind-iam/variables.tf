variable "name" {
  description = "Resource Name"
  type        = string
}

variable "bucket_arn" {
  description = "ARN of the project S3 bucket"
  type        = string
}

variable "training_pipeline_name" {
  description = "Name of the training pipeline"
  type        = string
}

variable "model_package_group_name" {
  description = "Name of the model package group"
  type        = string
}

variable "cards_feature_group_arn" {
  description = "ARN of the cards feature group"
  type        = string
}
