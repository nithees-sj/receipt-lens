# Nine alarms (the free tier covers ten), all sent to the topic setup.sh made with the
# owner's email subscribed. No alarm fires on missing data: a quiet app is a healthy app.

data "aws_sns_topic" "alerts" {
  name = var.alert_topic_name
}

locals {
  app_metric = { namespace = "ReceiptLens", dimensions = { service = local.name } }

  alarms = {
    dead-letters = {
      description = "A bill's message failed 5 times and moved to the dead-letter queue."
      namespace   = "AWS/SQS"
      metric      = "ApproximateNumberOfMessagesVisible"
      dimensions  = { QueueName = aws_sqs_queue.dead_letters.name }
      statistic   = "Maximum"
      period      = 300
      threshold   = 1
    }
    worker-errors = {
      description = "The worker function failed (not a bill it marked failed: the function itself)."
      namespace   = "AWS/Lambda"
      metric      = "Errors"
      dimensions  = { FunctionName = aws_lambda_function.functions["worker"].function_name }
      statistic   = "Sum"
      period      = 300
      threshold   = 1
    }
    janitor-errors = {
      description = "The hourly janitor failed: expired guests may not have been removed."
      namespace   = "AWS/Lambda"
      metric      = "Errors"
      dimensions  = { FunctionName = aws_lambda_function.functions["janitor"].function_name }
      statistic   = "Sum"
      period      = 3600
      threshold   = 1
    }
    api-5xx = {
      description = "The API answered with 5 or more server errors in 5 minutes."
      namespace   = "AWS/ApiGateway"
      metric      = "5xx"
      dimensions  = { ApiId = aws_apigatewayv2_api.main.id, Stage = "$default" }
      statistic   = "Sum"
      period      = 300
      threshold   = 5
    }
    lambda-throttles = {
      description = "Lambda turned calls away: the account's concurrency is used up."
      namespace   = "AWS/Lambda"
      metric      = "Throttles"
      dimensions  = {}
      statistic   = "Sum"
      period      = 300
      threshold   = 1
    }
    reader-busy = {
      description = "Bedrock said busy 10 or more times in 15 minutes; bills are waiting longer."
      namespace   = local.app_metric.namespace
      metric      = "ReaderBusy"
      dimensions  = local.app_metric.dimensions
      statistic   = "Sum"
      period      = 900
      threshold   = 10
    }
    bills-failed = {
      description = "5 or more bills failed in an hour."
      namespace   = local.app_metric.namespace
      metric      = "BillsFailed"
      dimensions  = local.app_metric.dimensions
      statistic   = "Sum"
      period      = 3600
      threshold   = 5
    }
    stuck-bills = {
      description = "The janitor failed bills stuck waiting or being read for over 15 minutes."
      namespace   = local.app_metric.namespace
      metric      = "StuckBillsFailed"
      dimensions  = local.app_metric.dimensions
      statistic   = "Sum"
      period      = 3600
      threshold   = 1
    }
    daily-reads-80 = {
      description = "80% of today's app-wide reads are used."
      namespace   = local.app_metric.namespace
      metric      = "AppReadsUsedPercent"
      dimensions  = local.app_metric.dimensions
      statistic   = "Maximum"
      period      = 3600
      threshold   = 80
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "all" {
  for_each = local.alarms

  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.description
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  period              = each.value.period
  evaluation_periods  = 1
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [data.aws_sns_topic.alerts.arn]
  ok_actions          = [data.aws_sns_topic.alerts.arn]
}
