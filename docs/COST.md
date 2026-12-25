# Cost

What Receipt Lens costs on AWS in Mumbai (ap-south-1): when nobody uses it, for 100 bills, and for one live test. Prices were read on **25 December 2026**. Numbers that only a live run can give are blank until the live tests run.

The account is on the AWS Free plan: there is no bill, and usage beyond the always-free allowances is paid from credits. The design spends nothing by the hour (see [decision 7](decisions/007-nothing-charged-by-the-hour.md)), and a $10 budget alerts at $5 and $10.

## Prices used

List prices, on demand, from the AWS Price List API (`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/region_index.json`, region ap-south-1).

| Service | What is charged | Price | Price list version |
|---|---|---|---|
| Bedrock, Nova 2 Lite, global inference profile billed in Mumbai | Input tokens | $0.35 per million | AmazonBedrock 20261223182958 |
| | Output tokens | $2.95 per million | |
| Lambda (arm64) | Requests | $0.20 per million | AWSLambda 20261210235912 |
| | Compute | $0.0000133334 per GB-second | |
| API Gateway HTTP API | Requests | $1.05 per million | AmazonApiGateway 20261210175445 |
| SQS standard | Requests | $0.40 per million | AWSQueueService 20261210175425 |
| DynamoDB on demand | Writes | $0.71 per million write units | AmazonDynamoDB 20261210175451 |
| | Reads | $0.1425 per million read units | |
| | Storage | first 25 GB free, then $0.285 per GB-month | |
| S3 Standard | Storage | $0.025 per GB-month | AmazonS3 20261214230727 |
| | Uploads (POST, PUT) | $0.005 per 1,000 | |
| | Downloads (GET) | $0.004 per 10,000 | |
| CloudWatch | Standard alarm | $0.10 per month | AmazonCloudWatch 20261217171758 |
| | Custom metric | $0.30 per month | |
| | Logs ingested | $0.67 per GB | |
| Cognito Lite | Monthly active user | $0.0055 | AmazonCognito 20261119183922 |

The model price is also in [tests/live/prices.json](../tests/live/prices.json), which the live cost test reads.

## Always-free allowances that apply here

From the AWS pricing pages, read on 25 December 2026. AWS's Free plan page says always-free allowances apply on both the Free and Paid plans, and credits cover only what goes beyond them.

| Service | Free each month | Receipt Lens uses |
|---|---|---|
| Cognito Lite (direct sign-in) | 10,000 monthly active users, with no end date | Guests are capped at 100 a day, so at most about 3,000 a month, plus members |
| CloudWatch | 10 standard alarms, 10 custom metrics, 5 GB of logs | 9 alarms, 9 custom metrics, logs kept 14 days |
| Lambda | 1 million requests and 400,000 GB-seconds | |
| DynamoDB | 25 GB of storage | |

## When nobody uses it

| Item | Within the free allowances | At list price, with no allowances |
|---|---|---|
| 9 CloudWatch alarms | $0 | $0.90 a month |
| 9 custom metrics (only billed in months they are sent) | $0 | up to $2.70 a month |
| Website files in S3 (a few MB) | | under $0.01 a month |
| Photos in S3 | | $0.025 per GB a month. Guests' photos are removed after a day. |
| DynamoDB items | $0 | $0 (under 25 GB) |
| Parameter Store (standard parameters), CloudFront, API Gateway, Lambda, SQS, Cognito | $0 with no traffic | $0 with no traffic |

**Idle cost: about $0 a month within the free allowances.** Without them, under $4 a month, nearly all of it alarms and metrics.

## 100 bills

The model is the main cost. Everything else per bill is a handful of requests at the prices above.

| Part, per bill | How it is worked out | Measured |
|---|---|---|
| Bedrock | (input tokens × $0.35 + output tokens × $2.95) ÷ 1,000,000, for each call (a second call only when the first answer does not fit) | _not measured yet_ |
| Worker Lambda | 1 GB × the read's duration × $0.0000133334. At most 60 seconds (its timeout): at most $0.0008. | _not measured yet_ |
| API calls | Start, "uploaded", then one poll every 2 seconds while reading; each a $1.05-per-million request and a short Lambda call | _not measured yet_ |
| SQS, DynamoDB, S3 | A few requests each | _not measured yet_ |

What we know before the live run: the model's answer is capped at 4,000 output tokens, so one call's output costs at most $0.0118. Input tokens (mostly the photo) are counted by Bedrock and reported by the live test.

**Cost of 100 bills: _not measured yet_.** The live `cost` test works it out from the token counts Bedrock returned during the 100-bill load test, using `tests/live/prices.json`.

## One live test

One run of the `live-tests` workflow with every test reads about 169 bills:

| Test | Bills read |
|---|---|
| load | 100 |
| faults (every fifth bill's first try fails before the model is called, so no tokens are spent on it) | 25 |
| accuracy | 40 |
| deletion | 4 |
| cost | 0 (it uses the load test's numbers) |

**Cost of one live test: about 1.7 × the cost of 100 bills, _not measured yet_.**

## What stops a surprise bill

- At most 200 reads a day for the whole app (plus 300 for the load-test account on test days). A day's model cost can never go above that many reads.
- The worker runs at most 5 at once.
- Every app role is limited by a permissions boundary to Amazon Nova models, so a costlier model cannot be switched on from GitHub.
- A $10 budget, credits excluded, emails at $5 and $10. It is made by `setup/setup.sh`, outside Terraform, so it exists before the first deploy and survives a destroy.
- The `destroy` workflow removes everything Terraform made, and checks that nothing tagged `Project=receipt-lens` is left.
