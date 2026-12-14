variable "aws_region" {
  description = "AWS region for the deploy role and stacks"
  type        = string
  default     = "us-east-1"
}

variable "github_repo" {
  description = "GitHub repository allowed to deploy, as owner/name"
  type        = string
  default     = "kamalakar0415/serverless-integration-pipeline"
}

variable "environments" {
  description = "GitHub environments whose jobs may assume the deploy role"
  type        = list(string)
  default     = ["dev", "int", "test", "prod"]
}
