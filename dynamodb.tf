# ---------------------------------------------------------------- inventory table (single table)
# PK = OWNER#<cognito sub>, SK = PRODUCT#<id> or MOVE#<id>#<timestamp>#<id>.
# One partition per shop: a caller can only reach their own items. The stream feeds low-stock alerts.
resource "aws_dynamodb_table" "inventory" {
  name         = "${local.name_prefix}-inventory"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = var.enable_pitr
  }

  server_side_encryption {
    enabled     = true
    kms_key_arn = local.data_kms_arn
  }

  deletion_protection_enabled = var.table_deletion_protection

  depends_on = [terraform_data.landing_zone_contract]
}
