# Architecture

Receipt Lens runs on AWS in Mumbai (ap-south-1) with no servers and nothing charged by the hour. Every piece is made by Terraform in `infra/`, except the few things `setup/setup.sh` makes once by hand (see the end).

## The picture

```mermaid
flowchart LR
  phone([Phone or laptop])
  cf[CloudFront<br/>headers, CSP, app routes]
  site[(S3: website)]
  api[API Gateway HTTP API<br/>JWT check, throttles]
  fn_api[Lambda: api]
  cognito[Cognito<br/>members and guests]
  photos[(S3: photos<br/>private)]
  queue[[SQS queue]]
  dlq[[Dead-letter queue]]
  worker[Lambda: worker<br/>at most 5 at once]
  bedrock[Bedrock<br/>Nova 2 Lite]
  db[(DynamoDB<br/>bills, counters)]
  janitor[Lambda: janitor<br/>every hour]
  alarms[CloudWatch alarms → SNS email]

  phone -->|HTTPS| cf
  cf --> site
  cf -->|/api/* + secret header| api
  api --> fn_api
  phone -->|sign in| cognito
  phone -->|photo, signed form, 5 min| photos
  fn_api --> db
  fn_api -->|signed links| photos
  photos -->|object created| queue
  queue --> worker
  queue -. after 5 tries .-> dlq
  worker --> photos
  worker --> bedrock
  worker --> db
  janitor --> db
  janitor --> cognito
  janitor --> photos
  dlq -.-> alarms
```

Public addresses: CloudFront, Cognito's sign-in endpoint, and the photo bucket's regional address for signed uploads and links. The API Gateway address exists too, but it answers 403 to any request without CloudFront's secret header.

## The path of one bill

1. **The browser shrinks the photo.** The long side becomes 2,000 pixels (a very long bill keeps at least 800 pixels across, up to 4,000 long), saved again as JPEG at most 8 MB. Saving again removes location data. The browser also takes a SHA-256 of the original file.
2. **`POST /api/bills`.** One DynamoDB transaction checks the person's limit and the app's limit, checks the photo is not already there, checks the account was not just deleted, counts one read and creates the bill as "uploading". The answer holds an S3 upload form that lasts 5 minutes and accepts exactly one key, only `image/jpeg`, 1 byte to 8 MB.
3. **The browser sends the photo straight to S3**, then says `POST /api/bills/{id}/uploaded` (the bill becomes "waiting").
4. **S3 puts a message on SQS.** The queue holds it until the worker takes it.
5. **The worker** takes one message at a time:
   - claims the bill with a conditional write, so a repeated message stops here;
   - checks the file's real content: the first bytes must say JPEG, PNG or WebP; Pillow opens it with that one decoder and a pixel limit; it is saved again as a clean JPEG;
   - calls Bedrock with a forced tool call; the answer must fit the schema, or it is asked once more;
   - turns the copy into a bill: amounts in whole paise, the date read day first, the total check (tax added or included), reasons such as "the total does not add up";
   - looks for a likely repeat (same shop, date, total and currency) and uses the person's chosen category for that shop;
   - writes the bill and the day's counts in one transaction that only succeeds if it still holds the claim.
6. **The browser asks for updates** (`GET /api/bills?ids=...`) every 2 seconds while a bill is unfinished, then stops.

States: uploading → waiting → reading → done, needs your check, failed, or not a bill.

## What happens when each part fails

| Part | What goes wrong | What the app does | Who notices |
|---|---|---|---|
| Browser | The tab closes during reading. | Nothing is lost: the bill is read anyway and appears when the app opens again. | The person. |
| Browser | The upload stops halfway. | The bill stays "uploading". The person can get a fresh form (no extra read) or delete it (the read is given back). The janitor removes uploads older than 60 minutes and gives the read back. | The person. |
| CloudFront | Down or misconfigured. | The site does not load. Nothing else is affected. | The deploy workflow's smoke test. |
| API Gateway | Too many requests. | 429 above 20 a second (bursts of 40) across the stage, and 1 a second for new guests. The browser waits and retries. | No alarm for API Gateway's own 429s; `lambda-throttles` fires if Lambda's concurrency runs out. |
| API Lambda | An unexpected error. | A plain 500 with no details. The error type is logged, never the message (it may quote a bill). | `api-5xx` alarm. |
| The origin secret | Missing from Parameter Store. | The API refuses every request: a missing setting never opens the API. | The smoke test. |
| Cognito | Sign-in fails, or the 50-email daily limit is reached. | Members cannot sign up or reset their password until the next day. Guests still work. | People. |
| S3 photos | The photo is gone when the worker looks. | The bill fails: "The photo did not finish uploading." | The person. |
| The file | Not a photo, a decompression bomb, over 8 MB. | The bill fails: "This file is not a photo we can read." The model never sees it. | The person. |
| SQS | A message arrives twice or before "uploaded". | The claim makes the second copy stop; "uploading" is accepted. | Nobody needs to. |
| Bedrock | Busy (throttled). | The message goes back to the queue with a random wait (up to 5 minutes); the bill shows "waiting". On the 5th failure the bill fails and can be tried again (twice, without another read). | `reader-busy` alarm. |
| Bedrock | Returns an answer that does not fit the schema, twice. | The bill fails: "We could not read this bill clearly." | `bills-failed` alarm if it happens often. |
| Bedrock | Cannot be called (access, model retired). | The bill fails and can be tried again later. The worker logs the error code. | `bills-failed` alarm (5 in an hour). |
| Worker | Crashes on a message 5 times. | The message goes to the dead-letter queue; the janitor fails the bill after 15 minutes. | `worker-errors`, `dead-letters` and `stuck-bills` alarms. |
| Worker | Stops halfway (timeout). | The claim expires and the next try takes the bill. | `worker-errors` alarm. |
| DynamoDB | A transaction fails its conditions. | Limits are never passed; two saves from two tabs give the second a "this bill changed" answer with the newer bill. | The person, in plain words. |
| Janitor | Fails. | Expired guests are hidden from every read anyway; DynamoDB TTL and the S3 one-day rule remove their data later. | `janitor-errors` alarm. |
| The whole app | 200 reads used today. | New reads are refused in plain words until midnight in India. Everything else keeps working. | `daily-reads-80` alarm at 80%. |

The alarms, what each means and what to do, are in [RUNBOOK.md](RUNBOOK.md).

## What setup.sh makes, outside Terraform

Run once in AWS CloudShell, so that they exist before the first deploy and survive a destroy:

- the Terraform state bucket (versioned, TLS only);
- the GitHub OIDC provider and the deploy role, which trusts only this repo's `production` environment;
- the permissions boundary every app role must carry (Bedrock limited to Amazon Nova models);
- the SNS topic for alarms, with the owner's email (the email goes only to AWS, never to GitHub);
- a $10 budget with alerts at $5 and $10, credits excluded.

Each is tagged `Project=receipt-lens-setup`; `setup/remove.sh` removes them.
