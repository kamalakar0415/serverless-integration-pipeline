# Bootstrap for the pipeline: a GitHub OIDC provider and a deploy role that
# only this repository can assume. No long-lived AWS keys are stored in GitHub.

terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Remote state in S3. Create the bucket once, then run:
  #   terraform init -backend-config="bucket=<your-state-bucket>"
  backend "s3" {
    key          = "integration-pipeline/bootstrap.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = "serverless-integration-pipeline"
      ManagedBy = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Only deployment jobs that run in this repo's GitHub environments.
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [for env in var.environments : "repo:${var.github_repo}:environment:${env}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name                 = "github-deploy-integration-pipeline"
  assume_role_policy   = data.aws_iam_policy_document.github_trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "deploy" {
  statement {
    sid = "CloudFormationStacks"

    actions = [
      "cloudformation:*",
    ]

    resources = [
      "arn:aws:cloudformation:${var.aws_region}:${data.aws_caller_identity.current.account_id}:stack/integration-pipeline-*/*",
      "arn:aws:cloudformation:${var.aws_region}:${data.aws_caller_identity.current.account_id}:stack/aws-sam-cli-managed-default/*",
      "arn:aws:cloudformation:${var.aws_region}:aws:transform/Serverless-2016-10-31",
    ]
  }

  statement {
    sid = "ServicesManagedByTheStack"

    actions = [
      "lambda:*",
      "apigateway:*",
      "events:*",
      "scheduler:*",
      "sqs:*",
      "s3:*",
      "logs:*",
      "cloudwatch:*",
      "secretsmanager:*",
      "xray:*",
      "cloudformation:ValidateTemplate",
      "cloudformation:ListStacks",
    ]

    resources = ["*"]
  }

  statement {
    sid = "StackRoles"

    actions = [
      "iam:CreateRole",
      "iam:DeleteRole",
      "iam:GetRole",
      "iam:TagRole",
      "iam:UntagRole",
      "iam:AttachRolePolicy",
      "iam:DetachRolePolicy",
      "iam:PutRolePolicy",
      "iam:DeleteRolePolicy",
      "iam:GetRolePolicy",
      "iam:PassRole",
    ]

    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/integration-pipeline-*"]
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "deploy-integration-pipeline"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}
