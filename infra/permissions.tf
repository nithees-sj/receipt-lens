# What each function may do, and nothing more. Every role also carries the permissions
# boundary from setup.sh, which caps what any role made by the deploy role can ever do.

locals {
  table_arns = [
    aws_dynamodb_table.bills.arn,
    "${aws_dynamodb_table.bills.arn}/index/*",
    aws_dynamodb_table.counters.arn,
  ]
  # Item reads and writes only: no table changes, no scans (the janitor adds Scan).
  item_actions = [
    "dynamodb:GetItem",
    "dynamodb:BatchGetItem",
    "dynamodb:Query",
    "dynamodb:PutItem",
    "dynamodb:UpdateItem",
    "dynamodb:DeleteItem",
    "dynamodb:BatchWriteItem",
    "dynamodb:ConditionCheckItem",
  ]
  photo_objects = "${aws_s3_bucket.photos.arn}/photos/*"

  # Bedrock: an inference profile (global. or apac.) needs the profile and the model in the
  # Regions the profile routes to; a model served in Mumbai needs only the model.
  model_parts      = split(".", var.model_id)
  model_is_profile = contains(["global", "apac"], local.model_parts[0])
  foundation_model = local.model_is_profile ? join(".", slice(local.model_parts, 1, length(local.model_parts))) : var.model_id
  profile_arn      = "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/${var.model_id}"

  function_policies = {
    api     = data.aws_iam_policy_document.api.json
    worker  = data.aws_iam_policy_document.worker.json
    janitor = data.aws_iam_policy_document.janitor.json
  }
}

data "aws_iam_policy_document" "api" {
  source_policy_documents = [data.aws_iam_policy_document.common["api"].json]

  statement {
    sid       = "Tables"
    actions   = local.item_actions
    resources = local.table_arns
  }
  statement {
    sid = "Photos"
    # PutObject and PutObjectTagging sign the upload form (a guest's form sets a tag);
    # GetObject signs photo links; DeleteObject removes a deleted bill's photo.
    actions   = ["s3:PutObject", "s3:PutObjectTagging", "s3:GetObject", "s3:DeleteObject"]
    resources = [local.photo_objects]
  }
  statement {
    sid       = "ListOnePersonsPhotos"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.photos.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["photos/*"]
    }
  }
  statement {
    sid       = "Queue"
    actions   = ["sqs:SendMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.bills.arn, aws_sqs_queue.dead_letters.arn]
  }
  statement {
    sid = "Users"
    actions = [
      "cognito-idp:AdminCreateUser",
      "cognito-idp:AdminSetUserPassword",
      "cognito-idp:AdminAddUserToGroup",
      "cognito-idp:AdminInitiateAuth",
      "cognito-idp:AdminGetUser",
      "cognito-idp:AdminDeleteUser",
    ]
    resources = [aws_cognito_user_pool.main.arn]
  }
  statement {
    sid       = "Settings"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.config.arn, aws_ssm_parameter.origin_secret.arn]
  }
  statement {
    # The origin secret is encrypted with the AWS-managed aws/ssm key, which AWS creates on
    # first use, so its ARN is not known in advance: allowed only through Parameter Store.
    sid       = "DecryptTheOriginSecret"
    actions   = ["kms:Decrypt"]
    resources = ["arn:aws:kms:${var.region}:${local.account_id}:key/*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "worker" {
  source_policy_documents = [data.aws_iam_policy_document.common["worker"].json]

  statement {
    sid       = "Tables"
    actions   = local.item_actions
    resources = local.table_arns
  }
  statement {
    sid       = "Photos"
    actions   = ["s3:GetObject", "s3:DeleteObject"]
    resources = [local.photo_objects]
  }
  statement {
    sid = "Queue"
    # Receive, delete and attributes for the queue trigger; visibility for the backoff.
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ChangeMessageVisibility",
    ]
    resources = [aws_sqs_queue.bills.arn]
  }
  statement {
    sid       = "Settings"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.config.arn, aws_ssm_parameter.fault_injection.arn]
  }

  dynamic "statement" {
    for_each = local.model_is_profile ? [] : [1]
    content {
      sid       = "ModelInMumbai"
      actions   = ["bedrock:InvokeModel"]
      resources = ["arn:aws:bedrock:${var.region}::foundation-model/${var.model_id}"]
    }
  }

  dynamic "statement" {
    for_each = local.model_is_profile ? [1] : []
    content {
      sid       = "InferenceProfile"
      actions   = ["bedrock:InvokeModel"]
      resources = [local.profile_arn]
    }
  }

  dynamic "statement" {
    for_each = local.model_is_profile ? [1] : []
    content {
      sid       = "ModelThroughProfile"
      actions   = ["bedrock:InvokeModel"]
      resources = ["arn:aws:bedrock:*::foundation-model/${local.foundation_model}"]
      condition {
        test     = "StringEquals"
        variable = "bedrock:InferenceProfileArn"
        values   = [local.profile_arn]
      }
    }
  }

  # A global profile may route anywhere; AWS names that destination with no Region.
  dynamic "statement" {
    for_each = local.model_parts[0] == "global" ? [1] : []
    content {
      sid       = "ModelThroughGlobalProfile"
      actions   = ["bedrock:InvokeModel"]
      resources = ["arn:aws:bedrock:::foundation-model/${local.foundation_model}"]
      condition {
        test     = "StringEquals"
        variable = "aws:RequestedRegion"
        values   = ["unspecified"]
      }
      condition {
        test     = "StringEquals"
        variable = "bedrock:InferenceProfileArn"
        values   = [local.profile_arn]
      }
    }
  }
}

data "aws_iam_policy_document" "janitor" {
  source_policy_documents = [data.aws_iam_policy_document.common["janitor"].json]

  statement {
    sid       = "Tables"
    actions   = concat(local.item_actions, ["dynamodb:Scan"])
    resources = local.table_arns
  }
  statement {
    sid       = "Photos"
    actions   = ["s3:DeleteObject"]
    resources = [local.photo_objects]
  }
  statement {
    sid       = "ListOnePersonsPhotos"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.photos.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["photos/*"]
    }
  }
  statement {
    sid       = "RemoveGuests"
    actions   = ["cognito-idp:AdminDeleteUser"]
    resources = [aws_cognito_user_pool.main.arn]
  }
  statement {
    sid       = "Settings"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.config.arn]
  }
}

# Logs to its own group, and traces.
data "aws_iam_policy_document" "common" {
  for_each = local.functions

  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.functions[each.key].arn}:*"]
  }
  statement {
    sid       = "Traces"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"] # X-Ray has no resource-level permissions for these
  }
}
