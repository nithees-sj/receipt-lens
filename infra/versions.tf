terraform {
  required_version = "1.17.3"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.9.1"
    }
  }

  # The state bucket is made by setup/setup.sh and named at init time:
  #   terraform init -backend-config="bucket=$TF_STATE_BUCKET"
  # The lock is a file beside the state (use_lockfile); no DynamoDB table is needed.
  backend "s3" {
    key          = "receipt-lens/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project = "receipt-lens"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name         = "receipt-lens"
  account_id   = data.aws_caller_identity.current.account_id
  boundary_arn = "arn:aws:iam::${local.account_id}:policy/${var.permissions_boundary_name}"
}
