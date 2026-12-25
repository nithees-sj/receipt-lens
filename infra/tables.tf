# On-demand tables: nothing is paid while nobody uses the app. The layout is in docs/PLAN.md
# and the same tables are made against moto by api/src/receipt_lens/local/resources.py.
# Encrypted at rest with DynamoDB's own key, which costs nothing (a KMS key would not).

resource "aws_dynamodb_table" "bills" {
  name         = "${local.name}-bills"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "userId"
  range_key    = "sk"

  attribute {
    name = "userId"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  attribute {
    name = "gsi1sk"
    type = "S"
  }
  attribute {
    name = "inflight"
    type = "S"
  }
  attribute {
    name = "inflightSince"
    type = "S"
  }

  # A person's bills by effective date: one month is a begins_with query.
  global_secondary_index {
    name            = "gsi1"
    projection_type = "ALL"
    key_schema {
      attribute_name = "userId"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "gsi1sk"
      key_type       = "RANGE"
    }
  }

  # Sparse: only bills still in the pipeline carry `inflight`.
  global_secondary_index {
    name            = "gsi2"
    projection_type = "ALL"
    key_schema {
      attribute_name = "inflight"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "inflightSince"
      key_type       = "RANGE"
    }
  }

  # Guests' items expire as a backstop to the hourly janitor.
  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }
}

resource "aws_dynamodb_table" "counters" {
  name         = "${local.name}-counters"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "key"

  attribute {
    name = "key"
    type = "S"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }
}
