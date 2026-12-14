output "deploy_role_arn" {
  description = "Add this as the AWS_ROLE_ARN repository secret in GitHub"
  value       = aws_iam_role.deploy.arn
}
