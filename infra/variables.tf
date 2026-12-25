variable "region" {
  description = "The only Region the AWS Free plan account uses."
  type        = string
  default     = "ap-south-1"

  validation {
    condition     = var.region == "ap-south-1"
    error_message = "Receipt Lens runs in ap-south-1 (Mumbai) only."
  }
}

variable "lambda_zip" {
  description = "The zip made by api/scripts/build_lambda.sh."
  type        = string
  default     = "../api/build/lambda.zip"
}

variable "model_id" {
  description = "The Bedrock model the worker reads bills with: an Amazon Nova inference profile (global. or apac.) or a Nova model served in Mumbai itself. It feeds both the app's config and the worker's permissions, so the two cannot drift apart. The permissions boundary from setup allows Nova models only, so a costlier model cannot be switched on from GitHub."
  type        = string
  default     = "global.amazon.nova-2-lite-v1:0"

  validation {
    condition     = can(regex("^((global|apac)\\.)?amazon\\.nova-[a-z0-9.-]+:[0-9]+$", var.model_id))
    error_message = "Give an Amazon Nova model id, such as global.amazon.nova-2-lite-v1:0. Another model needs setup/policies/boundary.json widened first."
  }
}

variable "tool_choice" {
  description = "How the worker forces the model to answer with the bill tool: name the tool, or \"any\" (the same thing when only one tool is offered). setup.sh says which one Bedrock accepts."
  type        = string
  default     = "tool"

  validation {
    condition     = contains(["tool", "any"], var.tool_choice)
    error_message = "tool_choice is \"tool\" or \"any\"."
  }
}

variable "alert_topic_name" {
  description = "The SNS topic setup.sh made, with the owner's email subscribed. Alarms publish to it."
  type        = string
  default     = "receipt-lens-alerts"
}

variable "permissions_boundary_name" {
  description = "The policy setup.sh made. Every role Terraform makes must carry it."
  type        = string
  default     = "receipt-lens-boundary"
}

variable "log_retention_days" {
  description = "How long Lambda and API logs are kept."
  type        = number
  default     = 14
}
