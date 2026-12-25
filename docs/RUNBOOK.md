# Runbook

What each alarm means and what to do. Every alarm sends an email through the SNS topic `receipt-lens-alerts` that `setup/setup.sh` made. In CloudWatch each alarm's name starts with `receipt-lens-` (for example `receipt-lens-dead-letters`). Run the commands in AWS CloudShell in Mumbai (ap-south-1).

Useful first steps for any alarm:

```bash
# The last hour of a function's errors (api, worker or janitor). Logs never hold bill contents,
# emails or tokens: only ids, codes and counts.
aws logs tail /aws/lambda/receipt-lens-worker --since 1h --filter-pattern '"level":"ERROR"'

# What is waiting and what has failed
aws sqs get-queue-attributes --queue-url "$(aws sqs get-queue-url --queue-name receipt-lens-bills --query QueueUrl --output text)" \
  --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible
```

The public "Behind the scenes" page shows the same live counts.

## dead-letters

**Means:** a bill's message failed 5 times and moved to the dead-letter queue. The janitor will fail that bill within 15 minutes, and the person can try it again.

**Do:**
1. Find the cause in the worker's errors (above). A crash with the same error on every try is a bug; a burst of Bedrock errors is an outage.
2. Fix the cause and deploy.
3. Move the messages back to the main queue to read them again:
   ```bash
   aws sqs start-message-move-task --source-arn "$(aws sqs get-queue-attributes --queue-url "$(aws sqs get-queue-url --queue-name receipt-lens-bills-dlq --query QueueUrl --output text)" --attribute-names QueueArn --query Attributes.QueueArn --output text)"
   ```
   Bills the janitor already failed are skipped by the worker; the person uses "Try again" for those.

## worker-errors

**Means:** the worker function itself failed (a crash or a timeout), not a bill it marked as failed.

**Do:** read the worker's errors. A timeout means a read took over 60 seconds: check Bedrock's latency in the logs (`latencyMs`). A crash is a bug: the message will be tried again, up to 5 times, then go to the dead-letter queue.

## janitor-errors

**Means:** the hourly janitor failed. Guests older than 24 hours may not have been removed yet.

**Do:** read the janitor's errors. Expired guests' bills are already hidden from every read, and DynamoDB TTL and the S3 one-day rule remove their data later, so nobody sees old data in the meantime. Fix and deploy; the next hourly run catches up. To run it now:
```bash
aws lambda invoke --function-name receipt-lens-janitor /dev/stdout
```

## api-5xx

**Means:** the API answered 5 or more server errors in 5 minutes.

**Do:** read the api function's errors. Each logs the error type and where it happened, never its message. If it started with a deploy, run the deploy workflow again from the last good commit.

## lambda-throttles

**Means:** Lambda turned calls away. The account's concurrency is used up (a new account may run only 10 functions at once).

**Do:** the worker is capped at 5 by the queue, so the API has the rest. Check for a flood of API calls (the API Gateway throttle should stop it at 20 a second). Bills keep waiting safely in the queue meanwhile. Do not add reserved concurrency: the brief rules it out.

## reader-busy

**Means:** Bedrock said "busy" 10 or more times in 15 minutes. Bills wait longer; the queue retries them with random waits of up to 5 minutes.

**Do:** usually nothing; it passes. If it lasts, check Bedrock's service health and the account's Nova 2 Lite quota in Service Quotas. A live test of 100 bills at once can cause this on a new account.

## bills-failed

**Means:** 5 or more bills failed in an hour.

**Do:** look at why. Failures carry a code: `bad_file` (not a photo), `photo_missing`, `reader_busy`, `unreadable` (the model's answer did not fit twice), `reader_unavailable` (Bedrock could not be called: access or a retired model), `stuck`. Many `reader_unavailable` means a setting or permission problem: check the model id in Parameter Store `/receipt-lens/config` and that `setup.sh`'s Bedrock check still passes.

## stuck-bills

**Means:** the janitor failed bills that were waiting or being read for over 15 minutes.

**Do:** look for worker errors or dead letters at the same time; the two usually come together. If neither, check the queue's event source mapping is enabled:
```bash
aws lambda list-event-source-mappings --function-name receipt-lens-worker --query 'EventSourceMappings[].State'
```

## daily-reads-80

**Means:** 80% of today's 200 app-wide reads are used. At 200, new reads are refused in plain words until midnight in India; everything else keeps working.

**Do:** if it is real use, nothing: the limit protects the cost. If it looks like abuse, the API access logs (`/aws/apigateway/receipt-lens`) show which routes are busy; they hold no addresses or user ids, by design. Limits live in Parameter Store `/receipt-lens/config` (`app_reads_per_day`, `guest_reads`, `member_reads_per_day`); a change takes effect within a minute, with no deploy. Raising them raises the possible cost.

## Not alarms, but worth knowing

- **Budget emails** at $5 and $10 come from AWS Budgets, credits excluded. At $10, run the `destroy` workflow if the cause is not clear.
- **Fault injection** (`/receipt-lens/fault-injection`) must be `off` except during the live faults test, which turns it on and back off.
- **Cognito's default email sender** sends at most 50 emails a day. If people say they got no code, that limit may be reached.
