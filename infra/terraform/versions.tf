terraform {
  required_version = ">= 1.6"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # State is kept locally (terraform.tfstate, git-ignored) for this single-operator PoC.
  # A team setup would use an encrypted S3 backend with state locking.
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = var.project
      Purpose   = "dissertation-poc"
      ManagedBy = "terraform"
      Data      = "synthetic-only"
    }
  }
}
