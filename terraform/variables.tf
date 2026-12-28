variable "aws_region" {
  type    = string
  default = "us-east-1"
}
variable "project_name" {
  type    = string
  default = "civicbridge"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,15}$", var.project_name))
    error_message = "Use 3–16 lowercase letters, numbers or hyphens; start with a letter."
  }
}
variable "environment" {
  type    = string
  default = "dev"
  validation {
    condition     = can(regex("^[a-z0-9]{2,8}$", var.environment))
    error_message = "Use 2–8 lowercase alphanumeric characters."
  }
}
variable "domain_name" {
  description = "Dedicated subdomain in the existing Route 53 public hosted zone."
  type        = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]+\\.[a-z]{2,}$", var.domain_name))
    error_message = "Provide a lowercase DNS name such as civicbridge.example.com."
  }
}
variable "hosted_zone_id" {
  type = string
}
variable "allowed_cidrs" {
  description = "Allow only trusted IPv4 CIDRs for initial testing; expand after a security review."
  type        = list(string)
  validation {
    condition     = length(var.allowed_cidrs) > 0 && alltrue([for cidr in var.allowed_cidrs : can(cidrnetmask(cidr))])
    error_message = "Provide at least one valid IPv4 CIDR."
  }
}
variable "instance_type" {
  type    = string
  default = "t3.small"
}
variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}
variable "db_multi_az" {
  type    = bool
  default = false
}
variable "protect_database" {
  description = "Enable RDS deletion protection and final snapshot for durable environments."
  type        = bool
  default     = false
}
variable "max_app_instances" {
  type    = number
  default = 3
  validation {
    condition     = var.max_app_instances >= 2 && var.max_app_instances <= 6 && floor(var.max_app_instances) == var.max_app_instances
    error_message = "Choose an integer from 2 to 6."
  }
}
variable "github_oidc_subject" {
  description = "Exact sub claim emitted by GitHub OIDC for the trusted main-branch workflow."
  type        = string
  validation {
    condition     = startswith(var.github_oidc_subject, "repo:") && endswith(var.github_oidc_subject, ":ref:refs/heads/main") && !strcontains(var.github_oidc_subject, "*")
    error_message = "Copy the exact main-branch GitHub OIDC subject, with no wildcard."
  }
}
variable "create_github_oidc_provider" {
  description = "Set false when token.actions.githubusercontent.com already exists in this AWS account."
  type        = bool
  default     = true
}
variable "alert_email" {
  description = "Optional Alertmanager and CloudWatch alert recipient; confirm the SNS subscription email."
  type        = string
  default     = ""
}
