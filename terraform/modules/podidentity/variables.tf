variable "name" {
  description = "Resource Name"
  type        = string
}

variable "cluster_name" {
  description = "The name of the EKS cluster"
  type        = string
}

variable "cert_manager_namespace" {
  description = "The namespace for cert-manager"
  type        = string
}

variable "external_dns_namespace" {
  description = "The namespace for external-dns"
  type        = string
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone ID"
  type        = string
}

variable "model_namespace" {
  description = "The namespace for the model"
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

variable "cards_feature_group_arn" {
  description = "ARN of the cards feature group"
  type        = string
}

variable "knative_namespace" {
  description = "The namespace for Knative Serving"
  type        = string
}
