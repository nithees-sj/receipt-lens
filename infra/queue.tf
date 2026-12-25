# Storage puts a message here for each photo that arrives; the worker reads them one at a
# time. A message that fails 5 times moves to the dead-letter queue, and an alarm says so.

resource "aws_sqs_queue" "dead_letters" {
  name                      = "${local.name}-bills-dlq"
  message_retention_seconds = 1209600 # 14 days, the most SQS keeps
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "bills" {
  name = "${local.name}-bills"
  # Six times the worker's 60-second timeout, as Lambda advises for queue triggers.
  visibility_timeout_seconds = 360
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead_letters.arn
    maxReceiveCount     = 5
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dead_letters" {
  queue_url = aws_sqs_queue.dead_letters.id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.bills.arn]
  })
}

data "aws_iam_policy_document" "bills_queue" {
  statement {
    sid       = "PhotoBucketSends"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.bills.arn]
    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.photos.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sqs_queue_policy" "bills" {
  queue_url = aws_sqs_queue.bills.id
  policy    = data.aws_iam_policy_document.bills_queue.json
}
