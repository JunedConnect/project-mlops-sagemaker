variable "name" {
  description = "Bucket name"
  type        = string
}

variable "versioning" {
  description = "Keep old versions of files: Enabled or Suspended"
  type        = string
}

variable "sse_algorithm" {
  description = "Encryption for the files: AES256 or aws:kms"
  type        = string
  default     = "AES256"
}
