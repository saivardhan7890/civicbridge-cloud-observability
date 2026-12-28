terraform {
  required_version = ">= 1.6.0, < 2.0.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}
provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}
data "aws_caller_identity" "current" {}
data "aws_availability_zones" "available" { state = "available" }
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}
locals {
  name            = "${var.project_name}-${var.environment}"
  azs             = slice(data.aws_availability_zones.available.names, 0, 2)
  public_cidrs    = ["10.42.0.0/24", "10.42.1.0/24"]
  app_cidrs       = ["10.42.10.0/24", "10.42.11.0/24"]
  db_cidrs        = ["10.42.20.0/24", "10.42.21.0/24"]
  app_origin      = "https://${var.domain_name}"
  artifact_bucket = "${local.name}-releases-${data.aws_caller_identity.current.account_id}-${var.aws_region}"
}
