variable "name" {
  description = "Repository name"
  type        = string
}

variable "image_tag_mutability" {
  description = "IMMUTABLE stops an existing tag being overwritten. MUTABLE allows it, which latest needs"
  type        = string
  default     = "IMMUTABLE"
}
