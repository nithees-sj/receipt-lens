# Names and public ids only: none of these is a secret. The member client id is in the
# website's code anyway, as every browser sign-in needs it.

output "site_url" {
  description = "The app's address."
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "distribution_id" {
  description = "For cache invalidation after a deploy."
  value       = aws_cloudfront_distribution.site.id
}

output "site_bucket" {
  description = "Where the deploy workflow copies the built website."
  value       = aws_s3_bucket.site.id
}

output "photo_bucket" {
  description = "Bill photos (private)."
  value       = aws_s3_bucket.photos.id
}

output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "member_client_id" {
  value = aws_cognito_user_pool_client.member.id
}

output "guest_client_id" {
  value = aws_cognito_user_pool_client.guest.id
}

output "bills_table" {
  value = aws_dynamodb_table.bills.name
}

output "counters_table" {
  value = aws_dynamodb_table.counters.name
}

output "queue_url" {
  value = aws_sqs_queue.bills.url
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.dead_letters.url
}

output "function_names" {
  value = { for k, f in aws_lambda_function.functions : k => f.function_name }
}

output "fault_injection_parameter" {
  value = aws_ssm_parameter.fault_injection.name
}

output "api_endpoint" {
  description = "The API's own address. The deploy check proves it refuses requests that skip CloudFront."
  value       = aws_apigatewayv2_api.main.api_endpoint
}
