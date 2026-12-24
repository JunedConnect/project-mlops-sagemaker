variable "name" {
  description = "Resource Name"
  type        = string
}

variable "bucket_name" {
  description = "Bucket that triggers the Lambda"
  type        = string
}

variable "bucket_arn" {
  description = "ARN of the bucket that triggers the Lambda"
  type        = string
}

variable "data_pipeline_name" {
  description = "SageMaker pipeline the Lambda starts"
  type        = string
}

variable "data_pipeline_arn" {
  description = "ARN of the SageMaker pipeline the Lambda starts"
  type        = string
}

variable "filter_prefix" {
  description = "Only files in this folder trigger the Lambda"
  type        = string
}

variable "filter_suffix" {
  description = "Only files ending with this trigger the Lambda"
  type        = string
}

variable "runtime" {
  description = "Python version to run on"
  type        = string
}

variable "timeout" {
  description = "Longest time the Lambda can run, in seconds"
  type        = number
}
