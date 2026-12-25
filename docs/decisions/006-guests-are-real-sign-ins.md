# 6. Guests are real Cognito users

## The question

Most interviewers will try the app without signing up. How does a visitor get in?

## Options

| Option | Good | Bad |
|---|---|---|
| A special "guest" path with no sign-in | Simple. | Two kinds of request to secure. Every private route would need a second check, and one mistake opens data. |
| Cognito identity pools (unauthenticated) | Managed guest identities. | Gives AWS credentials to the browser, a much bigger surface than a token for one API. |
| **Real Cognito users made by the backend** | Every request passes the same JWT check. The user id always comes from the verified token. | The backend must make, limit and delete these users. |

## Choice

`POST /api/guest` makes a Cognito user with a random name (`guest-<random>@guest.invalid`, a domain that never receives mail), puts it in the `guest` group, signs it in through a separate app client whose refresh tokens last one day, and seeds eight sample bills.

- Guest status comes from the group, which only an admin can set, not from the name.
- Guest creation is limited per visitor address (one IPv4 address or one IPv6 /64), per hour, and per day for the whole app. Addresses are stored only as a keyed hash.
- An hourly janitor deletes guests older than 24 hours with all their data. DynamoDB TTL and an S3 rule are the backstops, and reads hide expired guests' bills even before the janitor runs.

## What it costs us

- Guests count as Cognito monthly active users; at this scale they stay inside Cognito's free monthly allowance.
- The janitor, the limits and their tests (`test_account.py`, `test_limits.py`).
