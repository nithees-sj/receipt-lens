# Sign-in. Email and password on the Lite tier; guests are real users in the `guest` group,
# on their own app client whose refresh tokens last one day.

resource "aws_cognito_user_pool" "main" {
  name                     = local.name
  user_pool_tier           = "LITE"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  deletion_protection      = "INACTIVE" # the destroy workflow must be able to remove it
  mfa_configuration        = "OFF"

  password_policy {
    minimum_length                   = 10
    require_lowercase                = false
    require_numbers                  = false
    require_symbols                  = false
    require_uppercase                = false
    temporary_password_validity_days = 1
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  # Cognito's own sender: up to 50 emails a day, enough for a demo (see docs/RUNBOOK.md).
  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
    email_subject        = "Your Receipt Lens code"
    email_message        = "Your Receipt Lens code is {####}"
  }

  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }
}

resource "aws_cognito_user_group" "guest" {
  name         = "guest"
  user_pool_id = aws_cognito_user_pool.main.id
  description  = "Guests: three reads, removed after 24 hours"
}

resource "aws_cognito_user_group" "loadtest" {
  name         = "loadtest"
  user_pool_id = aws_cognito_user_pool.main.id
  description  = "The live load test's user, with its own daily read limit"
}

# The browser signs members in directly (USER_PASSWORD_AUTH over TLS).
resource "aws_cognito_user_pool_client" "member" {
  name                          = "${local.name}-member"
  user_pool_id                  = aws_cognito_user_pool.main.id
  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true
  access_token_validity         = 60
  id_token_validity             = 60
  refresh_token_validity        = 30
  read_attributes               = ["email", "email_verified"]
  write_attributes              = ["email"]

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

# Only the API signs guests in (ADMIN_USER_PASSWORD_AUTH); the browser can then refresh,
# for one day at most.
resource "aws_cognito_user_pool_client" "guest" {
  name                          = "${local.name}-guest"
  user_pool_id                  = aws_cognito_user_pool.main.id
  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true
  access_token_validity         = 60
  id_token_validity             = 60
  refresh_token_validity        = 1
  read_attributes               = ["email"]
  write_attributes              = []

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}
