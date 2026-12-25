# 3. Asking for updates, not a live connection

## The question

A bill takes a few seconds to read. How does the browser learn that it is done?

## Options

| Option | Good | Bad |
|---|---|---|
| WebSocket API (API Gateway) | Instant updates. | Connection ids must be stored and cleaned up, the worker must find and message the right connection, and sign-in on the socket is separate work. Charged per connection-minute. More to break, for updates that matter for a few seconds. |
| AppSync subscriptions | Managed real-time. | A second API with its own schema, auth and tests. |
| **Polling** | One small request to the API that already exists. Works through any network. Easy to test. | A little delay (up to 2 seconds) and some empty requests. |

## Choice

Polling. While any bill on screen is unfinished, the browser asks `GET /api/bills?ids=...` (up to 25 ids) every 2 seconds. When every bill is finished, it stops. A closed tab simply stops asking; reopening it picks up where things are.

## What it costs us

- One request every 2 seconds while a bill is being read, so a read of N seconds costs about N/2 requests (the real reading time is measured by the live test). API Gateway and Lambda requests at this scale are within the free tier.
- Up to 2 seconds of delay before the clean copy appears.
- Revisit if bills ever take minutes, or if the app shows other people's changes live.
