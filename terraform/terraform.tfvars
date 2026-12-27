# General
aws_tags = {
  Environment = "dev"
  Project     = "mlops-sagemaker"
  Owner       = "juned"
  Terraform   = "true"
}

# EKS
upgrade_support_type = "STANDARD"
node_group_name      = "eks-infra-node"
desired_size         = 3
max_size             = 3
min_size             = 3
instance_disk_size   = 50
instance_types       = ["t3.medium"]
capacity_type        = "SPOT"
admin_user_arn       = "arn:aws:iam::677276074604:user/Juned_non-root"
github_role_arn      = "arn:aws:iam::677276074604:role/github-cicd-role"

# Route53
domain_name = "lab.juned.co.uk"

# SageMaker
studio_user_profile_name = "juned"

# VPC
vpc_cidr_block                 = "10.0.0.0/16"
publicsubnet1_cidr_block       = "10.0.1.0/24"
publicsubnet2_cidr_block       = "10.0.2.0/24"
privatesubnet1_cidr_block      = "10.0.3.0/24"
privatesubnet2_cidr_block      = "10.0.4.0/24"
enable_dns_support             = true
enable_dns_hostnames           = true
subnet_map_public_ip_on_launch = true
availability_zone_1            = "eu-west-2a"
availability_zone_2            = "eu-west-2b"
route_cidr_block               = "0.0.0.0/0"