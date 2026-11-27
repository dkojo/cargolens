variable "region" {
  description = "AWS region."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name prefix for all resources."
  type        = string
  default     = "cargolens"
}

variable "allowed_cidrs" {
  description = "IP ranges allowed to reach the app over HTTPS, e.g. [\"203.0.113.7/32\"]. No default: access must be chosen explicitly."
  type        = list(string)
  validation {
    condition     = length(var.allowed_cidrs) > 0 && alltrue([for c in var.allowed_cidrs : can(cidrhost(c, 0)) && c != "0.0.0.0/0"])
    error_message = "Provide at least one valid CIDR; 0.0.0.0/0 (the whole internet) is not allowed."
  }
}

variable "instance_type" {
  description = "EC2 size. The serving tier needs no GPU or ML libraries, so a small burstable instance is enough."
  type        = string
  default     = "t3.small"
}

variable "root_volume_gb" {
  type    = number
  default = 20
}

variable "image_tag" {
  description = "Tag of the API image in ECR to run (set by infra/deploy.sh to the git commit)."
  type        = string
  default     = "latest-unset"
}

variable "budget_email" {
  description = "Optional: email address for an AWS Budgets alert. Empty = no budget alert created."
  type        = string
  default     = ""
  sensitive   = true
}

variable "monthly_budget_usd" {
  type    = number
  default = 25
}

variable "tls_mode" {
  description = "\"acme\" = Let's Encrypt certificate (needs port 80 reachable for the HTTP-01 challenge); \"internal\" = Caddy's own CA (browser warning, port 80 can stay closed)."
  type        = string
  default     = "acme"
  validation {
    condition     = contains(["acme", "internal"], var.tls_mode)
    error_message = "tls_mode must be acme or internal."
  }
}
