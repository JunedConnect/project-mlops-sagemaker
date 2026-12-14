#General

variable "aws_tags" {
  description = "Tags for Resources"
  type        = map(string)
}


#eks

variable "authentication_mode" {
  description = "The authentication mode for the EKS cluster"
  type        = string
}

variable "bootstrap_cluster_creator_admin_permissions" {
  description = "Whether to grant bootstrap cluster creator admin permissions"
  type        = bool
}

variable "cluster_version" {
  description = "EKS cluster version"
  type        = string
}

variable "endpoint_private_access" {
  description = "Whether the EKS cluster API server is reachable from private endpoints"
  type        = bool
}

variable "endpoint_public_access" {
  description = "Whether the EKS cluster API server is reachable from public endpoints"
  type        = bool
}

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


#podidentity

variable "cert_manager_namespace" {
  description = "The namespace for cert-manager"
  type        = string
}

variable "external_dns_namespace" {
  description = "The namespace for external-dns"
  type        = string
}

variable "external_secrets_namespace" {
  description = "The namespace for external-secrets"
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
