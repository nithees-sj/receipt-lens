# Parameter Store, standard tier (free).

resource "aws_ssm_parameter" "config" {
  #checkov:skip=CKV2_AWS_34:Not a secret: limits and the model id. The secret parameter below is encrypted.
  name        = "/${local.name}/config"
  description = "App settings (receipt_lens.config.AppConfig). Unset fields use the code's defaults."
  type        = "String"
  value = jsonencode({
    model_id    = var.model_id
    tool_choice = var.tool_choice
  })
}

# Turned on and off by the live-tests workflow, so Terraform leaves its value alone.
resource "aws_ssm_parameter" "fault_injection" {
  #checkov:skip=CKV2_AWS_34:Not a secret: an on/off switch.
  name        = "/${local.name}/fault-injection"
  description = "on: every fifth bill's first read fails once (live fault test). Normally off."
  type        = "String"
  value       = "off"

  lifecycle {
    ignore_changes = [value]
  }
}

# The header CloudFront adds to every API request; the API refuses requests without it, so
# the API's own address is no way around CloudFront. Encrypted with the free AWS-managed
# key. It lives only here, in CloudFront's settings and in the encrypted state.
resource "random_password" "origin_secret" {
  length  = 48
  special = false
}

resource "aws_ssm_parameter" "origin_secret" {
  name        = "/${local.name}/origin-secret"
  description = "The secret header CloudFront sends to the API."
  type        = "SecureString"
  value       = random_password.origin_secret.result
}
