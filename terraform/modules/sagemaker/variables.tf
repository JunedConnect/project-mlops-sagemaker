variable "name" {
  description = "Resource Name"
  type        = string
}

variable "vpc_id" {
  description = "VPC for SageMaker Studio"
  type        = string
}

variable "subnet_ids" {
  description = "Subnets for SageMaker Studio"
  type        = list(string)
}

variable "bucket_name" {
  description = "Bucket SageMaker reads from and writes to"
  type        = string
}

variable "bucket_arn" {
  description = "ARN of the bucket SageMaker reads from and writes to"
  type        = string
}

variable "studio_user_profile_name" {
  description = "Name of the SageMaker Studio user profile"
  type        = string
}

variable "auth_mode" {
  description = "How users sign in to Studio: IAM or SSO"
  type        = string
}
