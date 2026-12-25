# Résumé lines

Three lines for a résumé. Every number is measured; a blank is a number only the live tests can give. Fill each blank from the live test results (the `live-test-results` artifact of the `live-tests` workflow), and leave a line out if its blank can't be filled.

1. Built **Receipt Lens**, a serverless AI bill scanner on AWS (Lambda, SQS, DynamoDB, S3, Cognito, CloudFront, Bedrock Nova 2 Lite) that reads a bill photo in a median of ____ s and finished 100 bills sent at once in ____ s, with ____% of totals read correctly on a 40-bill test set, at $____ per 100 bills.
2. Made limits and processing exact under concurrency, using DynamoDB transactions and conditional claims on an SQS worker; found and fixed 12 rule violations in an adversarial hardening pass, including a race that let parallel requests reset every usage limit.
3. Backed it with 388 Python tests (100% branch coverage on money, date and limit logic), Playwright end-to-end and axe accessibility checks (0 problems), Lighthouse mobile 96–97 performance and 100 accessibility, and GitHub Actions deploy, live-test and destroy workflows that sign in to AWS with OIDC, so no keys are stored.

## Where each number comes from

| Number | Source | Status |
|---|---|---|
| Median seconds the model takes to read a bill | `load.json`, `readMs.p50` (milliseconds) | _not measured yet_ |
| Seconds until 100 bills sent at once are finished | `load.json`, `secondsUntilAllFinished` | _not measured yet_ |
| % of totals read correctly on 40 bills | `accuracy.json`, `totalPercent` | _not measured yet_ |
| $ per 100 bills | `cost.json`, `bedrockUsdForTheseBills` scaled to 100 bills, plus other services from Cost Explorer | _not measured yet_ |
| 12 rule violations found and fixed | [TEST-REPORT.md](TEST-REPORT.md), section 4 rule by rule | measured, 25 Dec 2026 |
| 388 Python tests, 100% branch coverage on the core modules | `make check`, [TEST-REPORT.md](TEST-REPORT.md) | measured, 25 Dec 2026 |
| 0 accessibility problems | axe in the design review and end-to-end tests | measured, 25 Dec 2026 |
| Lighthouse mobile 96–97 / 100 | `make lighthouse`, production build on a local computer | measured, 25 Dec 2026; the live site's score is _not measured yet_ |

Before line 3 says the workflows deploy and destroy, run each once and see it pass.
