# 7. Nothing charged by the hour

## The question

The AWS account runs on Free plan credits, and the brief sets cost as a hard limit. What may the design use?

## Choice

Only services that cost nothing when idle: CloudFront, S3, API Gateway HTTP API, Lambda, SQS, DynamoDB on demand, Cognito Lite, Parameter Store (standard), CloudWatch (within the free alarms and metrics), SNS and Bedrock per token.

Left out on purpose, each because it is charged by the hour or month whether used or not:

| Left out | What we did instead |
|---|---|
| NAT gateway, VPC endpoints | No VPC: Lambda reaches AWS services over AWS's own endpoints. |
| Load balancer, always-on server | API Gateway and Lambda. |
| Customer-managed KMS keys | AWS-managed keys (free). |
| Secrets Manager | A Parameter Store SecureString for the CloudFront origin secret. |
| AWS WAF (it also cannot be attached to CloudFront on this kind of account) | Stage throttles on API Gateway, and limits in the app. |
| Reserved or provisioned concurrency | The queue's maximum concurrency caps the worker at 5. |
| CloudFront and S3 access logs | API Gateway access logs, without addresses, kept 14 days. |

## What it costs us

- No per-visitor request limit (that needs WAF): one shared throttle protects the API.
- Checkov flags the missing customer keys, WAF and access logs. Each exception is written down with its reason in `infra/.checkov.yaml`.
- A $10 budget with alerts at $5 and $10, made by `setup/setup.sh` outside Terraform, so it exists before the first deploy and survives a destroy.
