output "user_name" {
  description = "Name of the IAM user"
  value       = aws_iam_user.kind.name
}

output "user_arn" {
  description = "ARN of the IAM user"
  value       = aws_iam_user.kind.arn
}
