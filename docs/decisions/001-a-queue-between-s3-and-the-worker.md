# 1. A queue between S3 and the worker

## The question

When a photo lands in S3, something must start reading it. S3 can call a Lambda function directly, or it can put a message on an SQS queue that the worker Lambda reads.

## Options

| Option | Good | Bad |
|---|---|---|
| S3 calls the worker directly | One less part. | If Bedrock is busy, the only retries are Lambda's two for an event call, then the event is dropped unless a failure destination is added. No place to see work that is waiting. No way to cap how many bills are read at once without reserved concurrency, which the brief rules out. |
| **S3 → SQS → worker** | Messages wait safely for up to 14 days. A busy model is handled by putting the message back with a delay. After 5 failed tries the message goes to a dead-letter queue and an alarm fires. The queue's maximum concurrency caps the worker at 5 at once. | One more part, and messages can arrive twice or out of order. |

## Choice

S3 → SQS → worker. Batch size 1, so one bad bill never holds up another. Visibility timeout 360 seconds, six times the worker's 60-second timeout. The dead-letter queue takes a message after 5 receives.

Messages arriving twice or out of order are handled in the code, not hoped away:

- The worker **claims** a bill with a conditional write before it reads it, so a second copy of the message finds it claimed and stops.
- A bill may still be "uploading" when its message arrives (S3 can be faster than the browser saying "uploaded"). The worker accepts both states.
- When Bedrock is busy, the worker sets the message's visibility to a random wait (up to 5 minutes) and reports that one item as failed. The waiting happens in the queue, where it costs nothing, not in a running Lambda.

## What it costs us

- SQS requests: within the free tier at this scale.
- More states to test. The tests cover a repeated message, the message before "uploaded", a slow model, a busy model, a model busy on every try, and the dead-letter queue (`api/tests/integration/test_pipeline.py`).
