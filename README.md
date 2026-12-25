# Receipt Lens

Take a photo of a shop bill. Receipt Lens copies the shop, date, items, tax and total, **checks that the numbers add up**, and shows where your money went each month. When a bill does not add up, it says by how much and asks you to look.

Serverless on AWS in Mumbai: CloudFront, API Gateway, Lambda, SQS, DynamoDB, S3, Cognito and Amazon Bedrock (Nova 2 Lite). Nothing is charged by the hour.

**Live site:** not deployed yet. The `deploy` workflow prints the address, and it goes here after the first deploy. The site runs on AWS Free plan credits, so it stops when they end (at most six months); the screenshots and [the demo script](docs/DEMO.md) stay.

<img src="docs/screenshots/design-preview/phone-bill-off-by.png" width="360" alt="A bill on a phone: the clean copy on pink paper with the stamp 'Off by ₹12.00', the lines adding up to ₹920.00 against a printed total of ₹932.00, and the photo of the bill below.">

_The phone view of a bill that does not add up. Taken from the web app on its built-in sample data, before the first deploy._

## Try it in one minute

1. Open the site and press **Try it now**. You get a guest session with eight sample bills, no sign-up.
2. Press **Add bills**, then take a photo of a real bill or choose **Use a sample photo**.
3. Watch the clean copy print line by line, then the stamp: **Adds up**, or **Off by ₹X** on pink paper with the difference marked.

A guest has 3 reads and is deleted, with every photo, after 24 hours.

## How it works

```mermaid
flowchart LR
  phone([Phone]) --> cf[CloudFront]
  cf --> site[(S3: website)]
  cf -->|/api/*| api[API Gateway<br/>+ Lambda]
  phone -->|signed upload| photos[(S3: photos)]
  photos --> queue[[SQS]]
  queue --> worker[Lambda worker<br/>5 at once]
  worker --> bedrock[Bedrock<br/>Nova 2 Lite]
  worker --> db[(DynamoDB)]
  api --> db
```

1. The browser shrinks the photo and asks the API for an upload form. **One DynamoDB transaction** checks every limit and counts the read before any AI call, so two requests at once can never pass a limit.
2. The photo goes straight to a private S3 bucket. S3 puts a message on SQS; the worker takes one at a time, at most 5 at once.
3. The worker checks the file is really a photo, then asks Bedrock to **copy** the bill into a fixed form through a forced tool call. The model never adds anything up.
4. The code does all the maths, in **whole paise**: the total check (tax added or included, discounts, round-off, refunds), the date (day first), and the reasons a bill needs your check.
5. The browser asks for updates every 2 seconds until the bill is finished.

More: [architecture and what happens when each part fails](docs/ARCHITECTURE.md), and [seven design decisions](docs/decisions/) with the options turned down.

## What was measured

| What | Result | Where |
|---|---|---|
| Automated tests | 388 Python tests, 55 web unit tests, 37 end-to-end tests at phone and desktop sizes, 202 design checks, 22 screenshot comparisons: all pass | this computer and GitHub Actions |
| Branch coverage of money, dates, total check, states, limits and sign-in | 100% (the build fails below it) | this computer |
| Accessibility (axe, every screen and state) | 0 problems | this computer |
| Lighthouse, mobile (performance / accessibility / best practices) | 96 to 97 / 100 / 100 on four pages; layout shift at most 0.065 | production build on this computer |
| Rules from the brief broken on purpose, then fixed with a test | 12 (for example: several deletes at once gave one read back several times) | [test report](docs/TEST-REPORT.md) |
| Reading accuracy on 40 bills (total, date, shop) | _not measured yet_ | live test |
| The model's reading time per bill (median) | _not measured yet_ | live load test |
| 100 bills sent at once: time until all are finished | _not measured yet_ | live load test |
| From opening the link to a read bill, on a phone | _not measured yet_ | timed by hand on the live site |
| Cost of 100 bills | _not measured yet_ | live test |

The live numbers come from the `live-tests` workflow against the deployed app, and are filled in here only from its results.

## Run it on your computer

Needs Python 3.14, Node 24 or later, and Docker (only for the screenshot and Lambda-image checks). No AWS account: local stand-ins replace AWS, and a fake reader replaces Bedrock.

```bash
make install   # Python and Node dependencies from the lock files
make dev       # the whole app on http://localhost:5173
make check     # every check, as CI runs it
```

`make help` lists the rest.

## Deploy to AWS

Four workflows, each started by one button in the Actions tab: `check` (runs on every push, no AWS), `deploy`, `live-tests` and `destroy`. GitHub signs in to AWS with OIDC, so no AWS keys are stored anywhere.

1. In AWS CloudShell, in the Mumbai Region, run
   `git clone https://github.com/nithees-sj/receipt-lens.git && cd receipt-lens && bash setup/setup.sh`.
   It first checks that Bedrock accepts the worker's exact call, then makes the state bucket, the deploy role (trusted only by this repo's `production` environment), a $10 budget and the alert email. Your email goes only to AWS.
2. Make a GitHub environment named `production` that only `main` can deploy from, and add the three variables the script prints.
3. Run **deploy**. It applies Terraform, uploads the site, then checks the live site, its security headers, and that the API refuses requests that skip CloudFront.
4. Run **live-tests**, then **destroy** when finished. Destroy checks that nothing tagged `Project=receipt-lens` is left.

What to do when an alarm fires: [runbook](docs/RUNBOOK.md).

## Cost

Idle: about $0 a month within AWS's always-free allowances (under $4 at list price, all of it alarms and custom metrics). The model costs $0.35 per million input tokens and $2.95 per million output tokens; the cost of 100 bills is measured by the live test. The app reads at most 200 bills a day, and every app role is limited to Amazon Nova models. Prices, sources and sums: [COST.md](docs/COST.md).

## Known limits

- Nova 2 Lite is reachable from Mumbai only through AWS's global inference profile, so a photo may be read outside India. The privacy page says so.
- One request limit (20 a second) is shared by every visitor. A per-visitor limit needs AWS WAF, which cannot be attached to CloudFront on this kind of account.
- The app's 200 reads a day can be used up on purpose, for example by many guests uploading files that are not photos: the read is counted before the file is checked. The limit exists to cap cost; it refills at midnight in India.
- Cognito's built-in email sends at most 50 emails a day, so sign-ups and password resets can run out.
- A bill whose printed numbers add up is "done", even if text on the bill tricked the model into copying different numbers.
- Everything that needs AWS is _not tested live yet_ until the live tests run. The list is in [PROGRESS.md](docs/PROGRESS.md).

## Documents

[Plan](docs/PLAN.md) · [Architecture](docs/ARCHITECTURE.md) · [Decisions](docs/decisions/) · [Runbook](docs/RUNBOOK.md) · [Cost](docs/COST.md) · [Test report](docs/TEST-REPORT.md) · [Interview notes](docs/INTERVIEW.md) · [Demo script](docs/DEMO.md) · [Résumé lines](docs/RESUME.md) · [Progress](docs/PROGRESS.md) · [Later](docs/LATER.md)
