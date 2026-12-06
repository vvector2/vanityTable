data "aws_region" "current" {}

# One user pool for the UI user and the sync job's machine client.
# No self sign-up: users are created by hand (aws cognito-idp admin-create-user).
resource "aws_cognito_user_pool" "main" {
  name                     = var.name
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  deletion_protection      = "ACTIVE"

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

# Cognito domain prefixes are global per region, hence the random suffix.
resource "random_id" "cognito_domain" {
  byte_length = 4
}

# Hosts the sign-in page (UI) and the token endpoint (sync job, client credentials).
resource "aws_cognito_user_pool_domain" "main" {
  domain       = "${var.name}-${random_id.cognito_domain.hex}"
  user_pool_id = aws_cognito_user_pool.main.id
}

# The Listings API as an OAuth resource server. Scopes map to docs/awsArchitecture.md, section Access:
# read and decide for the UI, create for the sync job, admin for deleting listings.
resource "aws_cognito_resource_server" "listings" {
  user_pool_id = aws_cognito_user_pool.main.id
  identifier   = "listings"
  name         = "Listings API"

  scope {
    scope_name        = "read"
    scope_description = "List listings and counts"
  }

  scope {
    scope_name        = "decide"
    scope_description = "Accept, reject or undo a listing"
  }

  scope {
    scope_name        = "create"
    scope_description = "Add listings found by the sync job"
  }

  scope {
    scope_name        = "admin"
    scope_description = "Delete listings"
  }
}

# Second resource server for /searches (docs/awsArchitecture.md, section Access): read for the UI and
# the sync job, write for the UI.
resource "aws_cognito_resource_server" "searches" {
  user_pool_id = aws_cognito_user_pool.main.id
  identifier   = "searches"
  name         = "Searches API"

  scope {
    scope_name        = "read"
    scope_description = "List and view saved searches"
  }

  scope {
    scope_name        = "write"
    scope_description = "Create and delete saved searches"
  }
}

# Machine client for admin calls (DELETE /listings/{id}): client credentials, admin scope only.
# Get a token with scripts/local/admin-token.ps1.
resource "aws_cognito_user_pool_client" "admin" {
  name         = "${var.name}-admin"
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["client_credentials"]
  allowed_oauth_scopes                 = ["${aws_cognito_resource_server.listings.identifier}/admin"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = ["ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors        = "ENABLED"

  access_token_validity = 60

  token_validity_units {
    access_token = "minutes"
  }
}

# Read by admin-token.ps1, so the secret is not a Terraform output.
resource "aws_ssm_parameter" "admin_client_secret" {
  name  = "/${var.name}/admin/cognito-client-secret"
  type  = "SecureString"
  value = aws_cognito_user_pool_client.admin.client_secret
}

# Sign-in client for the UI run on localhost (launch.ps1, the end-to-end test): same flow and scopes
# as the deployed UI client (modules/frontend), but only localhost callback URLs. It does not depend
# on CloudFront, so the default destroy (scripts/ci/nuke-env.sh without --hard) keeps it and its ID.
resource "aws_cognito_user_pool_client" "local" {
  count        = length(var.local_callback_urls) > 0 ? 1 : 0
  name         = "${var.name}-ui-local"
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes = [
    "openid",
    "email",
    "${aws_cognito_resource_server.listings.identifier}/read",
    "${aws_cognito_resource_server.listings.identifier}/decide",
    "${aws_cognito_resource_server.searches.identifier}/read",
    "${aws_cognito_resource_server.searches.identifier}/write",
  ]
  supported_identity_providers  = ["COGNITO"]
  callback_urls                 = var.local_callback_urls
  logout_urls                   = var.local_callback_urls
  explicit_auth_flows           = ["ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"

  access_token_validity  = 60
  id_token_validity      = 60
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}
