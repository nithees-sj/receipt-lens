# 4. Amazon Bedrock, not Amazon Textract

## The question

What turns a photo of a bill into text and numbers?

## Options

| Option | Good | Bad |
|---|---|---|
| Textract AnalyzeExpense | Made for receipts. Returns fields with confidence scores. | Not on the AWS Free plan (Paid plan only, checked on 24 Dec 2026). Gives no category, so a second service would be needed. Charged per page. |
| **Bedrock (Amazon Nova 2 Lite)** | Reads the photo and fills a fixed form through a tool call in one request. Suggests a category. Charged per token, and cheap per bill. On the Free plan. | Can misread or be told to misbehave by text on the bill. Nova 2 Lite is reachable from Mumbai only through the global inference profile, so the photo may be read outside India. |

## Choice

Bedrock, with Nova 2 Lite through `global.amazon.nova-2-lite-v1:0`. The model id is a setting, not code.

The model only **copies** what is printed, through a forced tool call whose schema is generated from the Pydantic model in `api/src/receipt_lens/reader/schema.py`. It never adds up anything. The code does every sum, checks the total, reads the date and decides the state. An answer that fails the schema is asked for once more, then the bill fails.

## What it costs us

- The privacy note says the photo may be read outside India.
- Prompt injection is limited, not impossible: printed text cannot set a state, a category outside the list, or an absurd amount, but a bill whose fake numbers add up is still "done".
- Accuracy is only known after the live test on 40 bills. Targets: total 95%, date 95%, shop 90%.
- If AWS ever refuses the global profile on this account, `setup.sh` stops before anything is made, and the fallback is a Nova model served in Mumbai.
