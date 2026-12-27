#General

variable "aws_tags" {
  description = "Tags for Resources"
  type        = map(string)
}


#eks

variable "upgrade_support_type" {
  description = "The support type for the upgrade policy."
  type        = string
}

variable "node_group_name" {
  description = "The name of the EKS node group"
  type        = string
}

variable "desired_size" {
  description = "Desired number of nodes"
  type        = number
}

variable "max_size" {
  description = "Maximum number of nodes"
  type        = number
}

variable "min_size" {
  description = "Minimum number of nodes"
  type        = number
}

variable "instance_disk_size" {
  description = "Disk size for instances"
  type        = number
}

variable "instance_types" {
  description = "List of instance types to be used within the cluster"
  type        = list(string)
}

variable "capacity_type" {
  description = "Type of capacity for the EKS node group"
  type        = string
}

variable "admin_user_arn" {
  description = "ARN of the IAM user with full access to the cluster"
  type        = string
}

variable "github_role_arn" {
  description = "ARN of the IAM role GitHub Actions uses"
  type        = string
}


#route53

variable "domain_name" {
  description = "The domain name for the Route53 hosted zone"
  type        = string
}


#sagemaker

variable "studio_user_profile_name" {
  description = "Name of the SageMaker Studio user profile"
  type        = string
}


#vpc

variable "vpc_cidr_block" {
  description = "CIDR block for the VPC"
  type        = string
}

variable "publicsubnet1_cidr_block" {
  description = "CIDR block for public subnet 1"
  type        = string
}

variable "publicsubnet2_cidr_block" {
  description = "CIDR block for public subnet 2"
  type        = string
}

variable "privatesubnet1_cidr_block" {
  description = "CIDR block for private subnet 1"
  type        = string
}

variable "privatesubnet2_cidr_block" {
  description = "CIDR block for private subnet 2"
  type        = string
}

variable "enable_dns_support" {
  description = "Enable DNS support in the VPC"
  type        = bool
}

variable "enable_dns_hostnames" {
  description = "Enable DNS hostnames in the VPC"
  type        = bool
}

variable "subnet_map_public_ip_on_launch" {
  description = "Whether to map public IP on launch for subnets"
  type        = bool
}

variable "availability_zone_1" {
  description = "Availability zone 1"
  type        = string
}

variable "availability_zone_2" {
  description = "Availability zone 2"
  type        = string
}

variable "route_cidr_block" {
  description = "CIDR block for the route"
  type        = string
}
