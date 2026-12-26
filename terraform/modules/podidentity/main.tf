resource "aws_iam_role" "cert-manager-role" {
  name = "${var.name}-cert-manager-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "pods.eks.amazonaws.com"
      }
      Action = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
}

resource "aws_iam_role_policy" "cert-manager-policy" {
  name = "cert-manager-policy"
  role = aws_iam_role.cert-manager-role.id
  policy = jsonencode({
    "Version" : "2012-10-17",
    "Statement" : [
      {
        "Action" : "route53:GetChange",
        "Effect" : "Allow",
        "Resource" : "arn:aws:route53:::change/*"
      },
      {
        "Action" : [
          "route53:ListResourceRecordSets",
          "route53:ChangeResourceRecordSets"
        ],
        "Effect" : "Allow",
        "Resource" : "arn:aws:route53:::hostedzone/${var.route53_zone_id}"
      },
      {
        "Action" : "route53:ListHostedZonesByName",
        "Effect" : "Allow",
        "Resource" : "*"
      }
    ]
  })
}


resource "aws_iam_role" "external-dns-role" {
  name = "${var.name}-external-dns-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "pods.eks.amazonaws.com"
      }
      Action = ["sts:AssumeRole", "sts:TagSession"]

    }]
  })
}

resource "aws_iam_role_policy" "external-dns-policy" {
  name = "external-dns-policy"
  role = aws_iam_role.external-dns-role.id
  policy = jsonencode({
    "Version" : "2012-10-17",
    "Statement" : [
      {
        "Action" : "route53:ChangeResourceRecordSets",
        "Effect" : "Allow",
        "Resource" : "arn:aws:route53:::hostedzone/${var.route53_zone_id}"
      },
      {
        "Action" : [
          "route53:ListTagsForResource",
          "route53:ListResourceRecordSets",
          "route53:ListHostedZones"
        ],
        "Effect" : "Allow",
        "Resource" : "*"
      }
    ]
  })
}

resource "aws_iam_role" "model-role" {
  name = "${var.name}-model-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "pods.eks.amazonaws.com"
      }
      Action = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
}

resource "aws_iam_role_policy" "model-policy" {
  name = "model-policy"
  role = aws_iam_role.model-role.id
  policy = jsonencode({
    "Version" : "2012-10-17",
    "Statement" : [
      {
        "Action" : "s3:ListBucket",
        "Effect" : "Allow",
        "Resource" : var.bucket_arn
      },
      {
        "Action" : "s3:GetObject",
        "Effect" : "Allow",
        "Resource" : "${var.bucket_arn}/pipelines/${var.training_pipeline_name}/runs/*"
      },
      {
        "Action" : "s3:PutObject",
        "Effect" : "Allow",
        "Resource" : "${var.bucket_arn}/logs/*"
      },
      {
        "Action" : "sagemaker:GetRecord",
        "Effect" : "Allow",
        "Resource" : var.cards_feature_group_arn
      }
    ]
  })
}

resource "aws_iam_role" "knative-role" {
  name = "${var.name}-knative-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "pods.eks.amazonaws.com"
      }
      Action = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
}

resource "aws_iam_role_policy_attachment" "knative-ecr-policy" {
  role       = aws_iam_role.knative-role.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

resource "aws_eks_pod_identity_association" "cert-manager" {
  cluster_name    = var.cluster_name
  namespace       = var.cert_manager_namespace
  service_account = "cert-manager"
  role_arn        = aws_iam_role.cert-manager-role.arn
}

resource "aws_eks_pod_identity_association" "external-dns" {
  cluster_name    = var.cluster_name
  namespace       = var.external_dns_namespace
  service_account = "external-dns"
  role_arn        = aws_iam_role.external-dns-role.arn
}

resource "aws_eks_pod_identity_association" "model" {
  cluster_name    = var.cluster_name
  namespace       = var.model_namespace
  service_account = "storage"
  role_arn        = aws_iam_role.model-role.arn
}

resource "aws_eks_pod_identity_association" "knative" {
  cluster_name    = var.cluster_name
  namespace       = var.knative_namespace
  service_account = "controller"
  role_arn        = aws_iam_role.knative-role.arn
}
