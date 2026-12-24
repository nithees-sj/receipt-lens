# Receipt Lens plan

## Context

Receipt Lens is a serverless AI bill scanner on AWS (ap-south-1). This page is the Stage 1 output of the build. It lists every gap or conflict found in the brief and the choice made, the data model, the API and the list of screens. It also says how stages 2 to 8 run.

Status of each stage lives in [PROGRESS.md](PROGRESS.md). Ideas outside the brief live in [LATER.md](LATER.md).

## What I checked on 24 Dec 2026, read-only

**Workspace**
- Tools: Python 3.14.10, Node 26.15, npm 12.2, git and gh. gh is logged in with `repo` and `workflow` scopes.
- Docker runs here. Playwright Chromium builds 1243 and 1248 are cached, and google-chrome-stable is installed.
- Not installed: Terraform, AWS CLI, uv. I'll download Terraform from releases.hashicorp.com into `.tools/`, which git ignores.

**AWS Free plan supported-services page**
- Supported: Bedrock, Cognito, API Gateway, Lambda (no Lambda@Edge), SQS, DynamoDB, S3, CloudFront (no Lambda@Edge), CloudWatch and Logs, X-Ray, Systems Manager, Budgets, SNS, EventBridge, IAM, KMS, CloudShell and Resource Groups.
- Paid plan only: Textract, Kinesis and FIS.
- The page also says: **"Multi-Region or cross-Region features are not supported for any services."** See G3.

**Bedrock: Nova 2 Lite model card**
- Mumbai: In-Region "No", Geo "No", Global "Yes".
- The profile `global.amazon.nova-2-lite-v1:0` is confirmed.
- Converse, image input and client-side tools are supported. Reasoning is off by default.
- The card says "EOL no sooner than Dec 02, 2026" and "Lifecycle: Active".
- I found no doc saying whether `toolChoice` can name a specific tool.

**Bedrock: IAM for the global profile**
Three resources are needed:
- the inference-profile ARN in ap-south-1;
- the Regional foundation-model ARN, with a `bedrock:InferenceProfileArn` condition;
- the global foundation-model ARN `arn:aws:bedrock:::foundation-model/amazon.nova-2-lite-v1:0`, with `aws:RequestedRegion = unspecified`.

**Bedrock: model access**
Amazon models need no access request. They are enabled on first use.

**Lambda:** the `python3.14` runtime is supported on arm64. It is deprecated from 30 Jun 2029.

**GitHub OIDC:** the docs confirm that repos created after 15 Jul 2026 use `repo:OWNER@OWNER-ID/REPO@REPO-ID:...`. The AWS guide uses `StringEquals` on `sub` and `aud = sts.amazonaws.com`.

**Budgets**
- `CostTypes.IncludeCredit = false` excludes credits. `FilterExpression` + `Metrics` is the newer option, and I'll confirm it in stage 5.
- A notification can have up to 10 email recipients plus 1 SNS topic.
- New email recipients must verify their address.

**Terraform:** CLI 1.17.3, aws 6.75.0, archive 2.8.1, random 3.9.1. `use_lockfile` is supported, and DynamoDB locking is deprecated.

**npm:** Fontsource Schibsted Grotesk 5.3.1 and Sometype Mono 5.3.1, react-aria-components 1.23, Vite 8.4.6, Playwright 1.66.1, Lighthouse 13.9.1.

## Gaps and conflicts, with the choice made

**Your details and repo hygiene**
- **G1. Blank details.**
  - Repo: I'll ask at stage 5. It's needed for the OIDC trust and the first push.
  - Name: I'll ask at stage 7, for the README and RESUME.
  - Email: it never enters the repo, GitHub or Terraform. `setup.sh` asks for it in CloudShell and gives it only to AWS: the budget and an SNS topic (G25).
- **G2. Commit author email.** Your global git email is a personal Gmail address, so every commit would put it in the repo history. **Decided:** a repo-local `git config user.email 178097041+nithees-sj@users.noreply.github.com`. Global settings are untouched.

**AWS account limits and model choice**
- **G3. Cross-Region conflict.**
  - The Free plan page says cross-Region features are not supported. Nova 2 Lite is reachable from Mumbai only through the global profile. Your brief says this is allowed.
  - I keep your choice. `setup.sh` makes the same Converse call the worker makes, with a tool and `toolChoice`. If AWS refuses it, the script stops with a plain explanation.
  - Fallbacks, your decision at that point: change the model ID parameter to a model served inside Mumbai, then re-run the accuracy test. Or move to the Paid plan.
- **G4. Model end of life.** The Nova 2 Lite "EOL no sooner than" date has passed, though the card still says Active. The model ID stays in Parameter Store, and the setup check would catch a retirement.
- **G5. Forcing the tool.** No doc says whether Nova 2 Lite accepts `toolChoice: {tool}`. I'll read the Nova 2 user guide in stage 3. A config switch falls back to `toolChoice: any`, which forces the same thing when only one tool is defined. The setup check and the live tests prove whichever one is used.

**Public addresses**
- **G6. "CloudFront is the only public address."**
  - Photo upload and photo viewing can't pass through CloudFront with Origin Access Control, because presigned S3 requests break.
  - Choice: they go straight to the private bucket's regional endpoint, using signed links that last 5 minutes.
  - The API Gateway default URL also stays reachable. CloudFront therefore adds a secret origin header, and the API returns 403 without it.
  - The secret is made by Terraform and stored as an SSM SecureString with the free AWS-managed key. It lives in encrypted Terraform state, never in the repo, outputs or logs.

**Photos**
- **G7. Very long bill vs the 2,000 px rule.** A 1:6 receipt shrunk to 2,000 px is about 330 px wide, which is unreadable.
  - Normal photos: long side 2,000 px.
  - Photos with an aspect ratio above 2.5: the short side stays at least 800 px and the long side is capped at 4,000 px.
  - Either way the result is JPEG, at most 8 MB, with location data removed.

**Read limits**
- **G8. When a read is counted.**
  - At upload-form creation, in one DynamoDB transaction with the limit checks. So the check happens before any AI call and can't race.
  - A repeated SQS message never counts again.
  - "Try again" on a failed bill doesn't count again. Each bill gets at most 2 manual retries, set in config.
  - Removing an upload that never finished gives the read back, because no AI call happened.
- **G9. Limit periods.**
  - Guest: 3 reads for the guest's whole 24 hours.
  - Member: 25 a day. App: 200 a day. Days end at midnight IST.
  - Load-test user: Cognito group `loadtest`, with its own 300-a-day counter that is outside the app's 200.

**Guests and members**
- **G10. Sample bills.**
  - Every new guest gets 8 already-read sample bills, labelled "Sample". Their photos are shared from a read-only `samples/` prefix.
  - Together they show: done, needs your check (the pink stamp), tax included, tax added, a discount, round-off, a refund and a foreign currency.
  - **Approved:** **"Use a sample photo"** in the upload panel. It gives a visitor without a paper bill a real read within one minute, and uses 1 of the 3 reads.
- **G11. A bill that truly doesn't add up**, for example the shop's own mistake, would stay pink forever. **Approved:** **"Accept as it is"**. The stamp then reads "Off by ₹12.00 · accepted".
- **G12. Members need a way back in.** **Approved:** **"Forgot password"** through Cognito.
- **G13. How members sign in.**
  - Email and password, with a confirmation code, on Cognito Lite.
  - Email comes from Cognito's default sender, which is limited to 50 emails a day. This goes in the known limits.
  - Email one-time codes would need SES production access, which the Free plan sandbox doesn't allow.
  - The browser calls Cognito directly using `USER_PASSWORD_AUTH` over TLS. The secure password (SRP) method needs a large library that would hurt the Lighthouse score.
- **G14. Guests as real Cognito users.**
  - The pool uses email as the username, so a guest's username is `guest-<random>@guest.invalid`. That domain is reserved and never receives mail.
  - Guest status comes from the Cognito group `guest`, which only an admin can set, not from the address.
  - Guests use a separate app client whose refresh tokens last 1 day, so a guest session can't outlive 24 hours.
  - Guest creation is limited per IP and for the whole app, using counters. The IP comes from `CloudFront-Viewer-Address`, which visitors can't fake, and is stored only as a hash.
- **G15. Deleting guests after 24 hours.**
  - An hourly janitor Lambda, run by an EventBridge rule, deletes each guest user and their data.
  - DynamoDB TTL and an S3 lifecycle rule are backstops. S3 rounds expiry up to the next midnight UTC, so a backstop alone could leave a photo for up to about 48 hours.
  - Every read also filters out expired items.
- **G16. Access tokens stay valid for up to 1 hour after an account is deleted.** Delete writes a tombstone. The bill-creation transaction checks it and returns 401, so no data can appear for a deleted user.

**Money, dates and CSV**
- **G17. CSV safety vs refunds.**
  - Rule followed: text cells that start with = + - @, tab or CR get a leading apostrophe.
  - Exception: amount columns. The code writes them from integers using only digits, a minus sign and a point, and leaves them numeric. Otherwise "-450.00" would become text in a spreadsheet.
  - Both cases are tested.
- **G18. Other currencies.**
  - Stored in that currency's own minor unit, such as cents or yen, and never added to INR.
  - Spending shows INR first and other currencies on separate lines.
  - The total check allows 1 major unit of the bill's currency.
  - If no currency is printed, INR is assumed.
- **G19. Dates.**
  - DD/MM comes first. `04/25/2026` can't be DD/MM, so it goes to needs your check; it isn't guessed as US format.
  - Two-digit years become 20YY.
  - "Future" means after today in IST.

**Bill behaviour**
- **G20. Learned categories.** A person's correction is saved for the normalised shop name. It applies to that shop's future bills, not to bills already read.
- **G21. Repeats.**
  - "Same photo twice": the browser takes a SHA-256 of the original file before shrinking it. The API refuses a known hash before any read is used.
  - "Looks like a repeat": after reading, a bill with the same normalised shop, date and total goes to needs your check. It offers "Keep both" or "Delete this one".
- **G22. Two tabs.**
  - PATCH needs `If-Match: <version>`.
  - A 409 returns the newer bill, and the UI lets the person review it before saving again.
  - A bill that is still being read can't be edited.
- **G23. Paper colours.**
  - uploading, waiting and reading: yellow.
  - done: white.
  - needs your check and failed: pink.
  - not a bill: white with a grey label. Nothing can be fixed; the only action is delete.
  - Every state also has a text label and an icon shape.
- **G24. "Behind the scenes" numbers.**
  - Waiting and reading come from a sparse index of bills in flight.
  - Done, failed and average reading time come from daily stats. They are written in the same transaction as the bill result, so each bill counts once.
  - The last live test is written by the live-tests workflow.
  - Anything missing shows "Not measured yet". CloudFront caches `/api/status` for 10 seconds.

**Cost and account protection**
- **G25. Budget and alarm email.**
  - `setup.sh` creates the budget, not Terraform: $10, with alerts at $5 and $10 of actual usage and `IncludeCredit=false`.
  - `setup.sh` also creates the SNS topic `receipt-lens-alerts`. Terraform alarms publish to it.
  - Your email never reaches GitHub or Terraform state. The protection exists before the first deploy and survives destroy.
  - You'll get confirmation emails from AWS to accept.
- **G26. Setup resources** are tagged `Project=receipt-lens-setup`, so the destroy check (`Project=receipt-lens`) doesn't count them. `remove.sh` deletes them.
- **G27. Deploy role and IAM.** The deploy role can create IAM roles, which could be used to escalate privileges. It may create roles only named `receipt-lens-*`, and only with the permissions boundary `receipt-lens-boundary` attached.
- **G28. "Only the AWS CLI"**: `setup.sh` also uses `curl` once, to read the two IDs from api.github.com. That call is public and needs no token. If it fails, the script asks you for the IDs.
- **G29. Lambda concurrency of 10.**
  - The worker is capped at 5 with the queue's maximum concurrency.
  - The API is throttled at the stage: rate 20 and burst 40, and the guest route rate 1 and burst 5. So the API can't starve the worker.
  - The live 100-bill client paces its requests and retries on 429.
- **G37. CloudWatch costs.**
  - The free tier covers 10 alarms and 10 custom metrics, so the design stays within 10 of each.
  - Logs are kept 14 days. There are no CloudFront access logs, because they cost money.
  - Checkov will flag the missing access logs and the lack of customer-managed KMS keys, which your cost rules forbid. Each exception is written down.
- **G41. The live link expires.** The Free plan ends after 6 months, or sooner if the credits run out. The README says so and points to screenshots and the demo video. Upgrading would be your decision.

**The bill pipeline**
- **G30. Bedrock busy.**
  - The worker sets the message's visibility to a full-jitter wait, `rand(0, min(300, 10·2^n))` seconds, and reports a batch item failure.
  - `maxReceiveCount = 5` sends the message to the DLQ. On the 5th failure the worker marks the bill failed.
  - Safety net: the janitor fails bills stuck in waiting or reading for over 15 minutes.
- **G31. Visibility timeout.** The worker timeout is 60 s, so the visibility timeout is 360 s. Botocore makes at most 2 attempts, so waiting happens in the queue, not in a billed Lambda.
- **G32. The "waiting" state.** The browser calls `POST /bills/{id}/uploaded` after S3 accepts the file. The worker accepts a bill that is uploading or waiting, so a worker faster than the browser is fine. This is the "messages in the wrong order" test.
- **G33. Checking the real file.**
  - The worker checks the magic bytes: JPEG, PNG or WebP.
  - It decodes the image with Pillow, with a pixel limit against decompression bombs.
  - It checks the 8 MB limit again.
  - If the file fails, the bill shows failed: "This file isn't a photo we can read".

**API and tooling**
- **G34. OpenAPI, written from code.**
  - The Pydantic models and the Powertools resolver produce `api/openapi.json`, which is committed.
  - `openapi-typescript` produces `web/src/api/schema.gen.ts`.
  - CI fails if either file is stale. Schemathesis tests the running local API against the file.
- **G35. Authorisation.**
  - In AWS, the HTTP API JWT authorizer rejects bad and expired tokens before Lambda runs, which costs nothing.
  - Locally, the dev server runs the same check with the same code, against moto's keys.
  - The router also refuses private routes that have no claims, as a second layer.
  - Only this API may invoke the Lambda.
- **G36. Tracing.** HTTP APIs don't emit X-Ray traces. Traces start in Lambda, through the Powertools Tracer, and cover the DynamoDB, S3, SQS and Bedrock calls.
- **G38. SPA routing.** CloudFront Functions aren't named on the Free plan page; only Lambda@Edge is excluded. A CloudFront Function will rewrite app routes to `index.html`. If AWS refuses it, the fallback is copying `index.html` to each fixed route at build time.
- **G39. Python and Docker.** Python 3.14 runs here, so tests run on 3.14 both locally and in CI. Docker works, so screenshot baselines are made in the same Playwright container image CI uses, and fonts render the same.
- **G40. Scanners.** Secret scan: gitleaks, from a digest-pinned container, locally and in CI. Package scan: pip-audit and npm audit. Shell: shellcheck-py. Workflows: actionlint-py.
- **G42. Session storage.** The refresh token is kept in localStorage, so a closed tab can resume while bills are read. This is mitigated by a strict CSP and no third-party scripts, and is documented.
- **G43. What Spending counts.** Done bills only. Bills that need your check show as "3 bills not counted until checked", with a link.
- **G45. What local tests can prove.** Without AWS, the photo situations (blurred, handwritten and so on) can only test what the app does with the reader's answer, using the fake reader. Real reading quality is measured only in the live accuracy run, and the report says so.
- **G46. Bedrock quotas.** A new account's quota for Nova 2 Lite may throttle the 100-bill test. The retry path absorbs it, but the 5-minute target could be missed. We'll report the real time.

## Architecture: key settings

**Path of one bill**
1. The browser shrinks the photo (G7) and hashes the original.
2. `POST /api/bills` runs one transaction: limits, photo-hash dedup, tombstone check and bill put. It returns a presigned POST with an exact key, `image/jpeg` and a size of 1 B to 8 MB, valid for 5 minutes.
3. The browser uploads the photo to S3. An `ObjectCreated` event goes to SQS. The queue's visibility timeout is 360 s, with a DLQ after 5 receives.
4. The worker runs with batch size 1, at most 5 at once, and reports batch item failures. It:
   - claims the bill (a conditional update with a lease token);
   - checks the file content;
   - calls Bedrock Converse with a tool, at temperature 0, and checks the answer with Pydantic (one re-ask);
   - interprets the answer: amounts in paise, the date, the total check, the reasons;
   - looks for repeats and applies the shop's learned category;
   - writes one transaction: the bill (condition: claim token and version) plus daily stats.
5. The browser polls `GET /api/bills?ids=` every 2 s while any bill is unfinished.

**Lambdas**
All are arm64, `python3.14`, built from one zip with a separate handler each, and each has its own IAM role.
- `receipt-lens-api`: 512 MB, 10 s.
- `receipt-lens-worker`: 1024 MB, 60 s.
- `receipt-lens-janitor`: 256 MB, 300 s, run every hour.

**Parameter Store**
- `/receipt-lens/config`: one JSON parameter for limits, the model ID, the prompt version, retry and backoff, guest hours and `toolChoice` mode.
- `/receipt-lens/fault-injection`: default `off`. When `on`, every fifth bill's first AI call fails once.
- `/receipt-lens/origin-secret`: the SecureString from G6.

**CloudFront**
- `/`: the website bucket through Origin Access Control, with a CloudFront Function for SPA routing.
- `/api/*`: the HTTP API, with caching disabled and the managed origin request policy `AllViewerExceptHostHeader`, plus `CloudFront-Viewer-Address`.
- `/api/status`: cached for 10 seconds.
- Response headers policy:
  - HSTS, nosniff, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` and COOP.
  - CSP: `default-src 'self'; img-src 'self' blob: data: <bucket-host>; connect-src 'self' https://cognito-idp.ap-south-1.amazonaws.com <bucket-host>; font-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'`.

**Alarms (10 at most), sent to the SNS topic from setup**
- DLQ has messages
- worker errors
- API 5xx
- Lambda throttles
- Bedrock throttling
- app daily limit 80% used
- stuck bills swept
- janitor errors

## Data model (DynamoDB, on-demand)

**`receipt-lens-bills`**: PK `userId` (the Cognito `sub`), SK by item type.

| SK | What it holds |
|---|---|
| `BILL#<ulid>` | One bill. Fields below. |
| `PHOTO#<sha256>` | billId and addedAt. Used for same-photo detection; deleted with the bill. |
| `SHOP#<normalised>` | The category the person chose for that shop. |
| `PROFILE` | isGuest, createdAt and expiresAt (guests). |

Bill fields:
- **Identity and state:** `billId`, `state` (`uploading|waiting|reading|done|needs_check|failed|not_bill`), `version` (int), `createdAt`, `updatedAt`, `source` (`upload|sample_photo|sample`).
- **Photo:** `photoKey`, `photoSha256`, `photoBytes`, `width`, `height`.
- **What was read:** `shopName`, `shopNorm`, `billDate` (ISO or null), `billDateRaw`, `currency`, `items[{description, quantity, amountMinor}]`, `adjustments[{kind: tax|charge|discount|round_off, label, amountMinor}]`, `totalMinor`.
- **Total check:** `check{taxMode: added|included|none|null, itemsMinor, expectedMinor, differenceMinor, acceptedByPerson}`.
- **Category and reasons:** `category`, `categorySource` (`ai|shop_rule|person`), `reasons[]` (`total_mismatch, date_missing, date_future, date_ambiguous, total_unreadable, two_bills, possible_repeat, currency_unclear`), `repeatOf`, `quality[]` (`blurry, dark, cut_off, rotated, handwritten`).
- **Reading record:** `reading{modelId, promptVersion, inputTokens, outputTokens, latencyMs, attempts, readAt}`.
- **Worker bookkeeping:** `claim{token, expiresAt}`, `failure{code, message}`, `retries`, `countedDay`.
- **Index and expiry keys:** `gsi1sk = <effectiveDate>#<ulid>`, `inflight = "1"` (sparse) with `inflightSince`, `expiresAt` (TTL, guests only).

Indexes:
- **GSI1 (by user and month):** PK `userId`, SK `gsi1sk`. A month is `begins_with("2026-12")`. The effective date is the bill date, or the upload date in IST when the bill date is missing.
- **GSI2 (in flight, sparse):** PK `inflight`, SK `inflightSince`. Used for the status counts and the janitor's sweep.

**`receipt-lens-counters`**: PK `key`. Limit counters change only with conditional updates. Daily keys expire after 3 days.
- `READS#USER#<id>#<yyyy-mm-dd>`
- `READS#GUEST#<id>`
- `READS#APP#<day>`
- `READS#TEST#<day>`
- `GUESTS#IP#<hash>#<hour>` and `GUESTS#APP#<hour>` / `#<day>`
- `STATS#<day>` (done, needs_check, failed, not_bill, readMsTotal, readCount)
- `TOMBSTONE#<userId>`
- `LIVETEST#latest`

**Monthly totals** are worked out when read: two GSI1 queries (this month and last). Write down when this changes: past about 2,000 bills a month for one person, or a p95 over 300 ms. At that point, keep monthly totals updated with DynamoDB Streams.

## API (all under `/api`; JSON; errors are `{code, message, details}` in plain English)

| Route | Auth | Purpose and main errors |
|---|---|---|
| `GET /health` | public | Deploy smoke test |
| `GET /status` | public | Behind the scenes: waiting, reading, done today, failed today, average read ms, queue and DLQ depth, last live test. Missing values are null. |
| `POST /guest` | public, rate-limited | Creates a guest, seeds 8 samples and returns tokens. 429 when guests are limited. |
| `GET /me` | JWT | isGuest, reads left, limit reset time |
| `GET /bills` | JWT | Query: `month, category, state, q, cursor, limit`, or `ids=` (25 at most, for polling) |
| `POST /bills` | JWT | Body: `{sha256, bytes, width, height, source}`. Returns `{bill, upload{url, fields, expiresAt}}`. 409 `duplicate_photo {billId, addedOn}`. 429 `limit_reached {scope, limit, resetsAt}`. |
| `POST /bills/{id}/upload-form` | JWT | A fresh form for an upload that stopped. No new read. |
| `POST /bills/{id}/uploaded` | JWT | uploading → waiting, idempotent |
| `GET /bills/{id}` | JWT | The bill plus `photoUrl`, signed for 5 minutes |
| `PATCH /bills/{id}` | JWT, `If-Match` | Corrections. The server re-runs the checks. 409 `version_conflict {current}` or `still_reading`. |
| `POST /bills/{id}/accept` | JWT, `If-Match` | Accept as it is |
| `POST /bills/{id}/retry` | JWT | failed → waiting, re-queued. 2 at most. |
| `DELETE /bills/{id}` | JWT | Deletes the bill, its photo and its hash. Refunds the read if the bill never left uploading. |
| `GET /spending?month=` | JWT | Month is optional: without it, the latest month with bills. Per currency: total, previous total, change, by category, by day, top 5 shops (only shops with a positive total, so a refund never counts as a "biggest shop"), and the needs-check count |
| `GET /spending/export?month=` | JWT | `text/csv`, safe cells |
| `DELETE /account` | JWT | Photos, items and counters, then the tombstone, then the Cognito user. Safe to retry. |

Every bill route uses the token's `sub` as the partition key, so another person's bill is simply "not found" (404).

## Screens and their states

Every data screen designs: loading, empty, error (with what to do next), offline, very long names and very large amounts.

1. **Start (`/`).** A sample photo beside its clean copy with the stamp, then "Try it now" and "Sign in". States: creating guest, guest limit reached, error.
2. **Sign in, Create account, Confirm code, Forgot password.** States: wrong password, unconfirmed account, code expired, email taken, too many tries.
3. **Bills (`/bills`).**
   - Ledger rows grouped by day, newest first, showing shop, category, total and a state label on that state's paper colour.
   - Search by shop. Filters: month, category, state.
   - Drop zone, file picker and camera, with progress for each photo. Phone: a fixed "Add bills" button at the bottom.
   - States: empty, uploading, duplicate photo, limit reached, upload stopped, offline paused.
4. **One bill (`/bills/:id`).**
   - Desktop: the right pane. Phone: a full page.
   - The photo with zoom and rotate. The clean copy with lines printing in, plus the stamp ("Adds up" in green, or "Off by ₹X" on pink with the difference marked).
   - Edit mode. Arrow keys move to the previous or next bill.
   - States: reading, failed with "Try again", not a bill, two bills, repeat, version conflict, still reading.
5. **Spending (`/spending/:month`).** Total and change from last month, by category, by day (SVG with a table behind it), the top 5 shops, other currencies listed separately, and "Download CSV". States: no bills, only bills that need a check.
6. **Behind the scenes (`/behind-the-scenes`).** The live counts, the average read time, the last live test, and "Not measured yet" where a number is missing. Public.
7. **Account (`/account`).** Who you are, reads left, Sign out, and "Delete my account" (a dialog where you type DELETE). Guests see when their data expires.
8. **Privacy (`/privacy`)** and **Not found.**

## Repo layout

```
Makefile                 make dev | check | test | lint | fmt | screenshots
api/                     pyproject.toml, uv.lock, openapi.json
  src/receipt_lens/      config, money, dates, total_check, states, limits, models,
                         repo/{bills,counters}, storage, csv_export, interpret,
                         reader/{base,bedrock,fake,prompt,schema},
                         handlers/{api,worker,janitor}, local/ (moto dev server)
  tests/                 unit/ property/ integration/ contract/
  scripts/               build_lambda.sh, export_openapi.py
web/                     Vite + React 19 + strict TS, react-aria-components, TanStack Query,
  src/                   styles/tokens.css, api/ (generated types + openapi-fetch),
                         auth/, lib/{money,dates,image,states}, components/, screens/,
                         mocks/ (MSW scenarios, dev only)
  public/samples/        code-drawn sample bills
tests/                   e2e/ (Playwright: flows, a11y, keyboard, network, visual),
                         lighthouse/, live/ (load, faults, accuracy, cost, deletion),
                         bills/ (generator, ground truth)
infra/                   *.tf by area, .checkov.yaml with written exceptions
setup/                   setup.sh, remove.sh, policies/*.json
docs/                    PLAN, PROGRESS, LATER, ARCHITECTURE, decisions/, RUNBOOK, COST,
                         TEST-REPORT, INTERVIEW, DEMO, RESUME, design/REVIEW.md, screenshots/
.github/workflows/       check.yml deploy.yml live-tests.yml destroy.yml
```

**`make dev` (one command)** does this:
- creates `.venv` and installs uv and the dependencies, then runs `npm ci`;
- starts the moto server with S3, SQS, DynamoDB, Cognito and SSM, and creates the same resources Terraform does;
- starts the local API adapter (the Lambda handler plus the JWT check) and a worker loop with the fake reader;
- starts Vite, which forwards `/api` to the adapter.

**The fake reader** matches photos to known samples by a perceptual hash, so a match survives the browser re-encoding. It returns that sample's ground truth. For other photos it returns a fixed demo answer, labelled as such. Tests can switch on slow, busy, invalid-answer and wrong-answer modes.

## Stages 2 to 8

Each stage ends the same way:
- run every check that applies, and fix what fails;
- commit, with the attribution line;
- update `docs/PROGRESS.md`;
- report what works (with commands and results), what's left, and a few interview lines.

**Stage 2: Design**
- Build `tokens.css` and the components: Button, TextField, Select, Dialog, Menu, StateLabel, PaperRow, CleanCopy, Stamp, Money, ProgressRow, banners and empty states.
- Build every screen, backed by MSW fixture scenarios (`?scenario=`).
- Check with fontTools that the woff2 files contain U+20B9 (₹).
- Write the sample bill generator: invented shops in Indian cities, aged with rotation, blur, shadow, folds and fade.
- A Playwright script takes screenshots of every screen and state at 360 and 1280. Two review rounds go in `docs/design/REVIEW.md`. Overflow is checked at 768 and 1536 too.
- Run axe on every state.
- Show you the best screenshots.

**Stage 3: Backend**
- Pure modules first, tested as they're written: money, dates, total_check, states, limits.
- Hypothesis property tests for the total check.
- moto integration tests: upload to finished bill, repeated messages, messages in the wrong order, slow AI, failing AI, wrong AI answer, DLQ, two edits at once, account deletion during a read.
- Permission tests for every route.
- Bedrock reader: prompt, tool schema, Pydantic, one re-ask, token accounting. Tested with botocore Stubber.
- Export OpenAPI; generate the TS types. Schemathesis contract test.
- 100% branch coverage enforced on money, dates, total_check, states, limits and authorisation.

**Stage 4: Connect**
- Swap MSW for the real local stack.
- Playwright at phone and desktop sizes: guest session, upload, correct a field, spending changes, export, delete account, slow network, offline during an upload, back button, tab closed while reading, two tabs editing.
- Keyboard-only main task, and axe with zero problems.
- Visual baselines made in the Playwright container.
- Lighthouse (mobile) on the production build served locally.

**Stage 5: AWS**
- Terraform split by area, with exact pinned versions, `use_lockfile`, `Project=receipt-lens` default tags and `force_destroy` on buckets.
- `setup.sh` and `remove.sh`. Before relying on them, read the IAM OIDC thumbprint docs and the Budgets `FilterExpression` docs.
- The four workflows: actions pinned by SHA, least permissions per job, one shared concurrency group, environment `production`.
- Local checks: `terraform fmt/validate`, Checkov, shellcheck and actionlint.
- **Ask you for the repo**, push, and watch `check` with `gh run watch`.

**Stage 6: Harden**
- Run the full list.
- Go through section 4 rule by rule and try to break each one. The table goes in `TEST-REPORT.md`.
- Run a security review of the branch, then fix what it finds.

**Stage 7: Hand over**
- Write every document from section 11, using measured numbers only and blanks otherwise.
- Push.
- Give you the exact steps:
  - the CloudShell command;
  - the GitHub values: `AWS_ROLE_ARN`, `AWS_REGION` and `TF_STATE_BUCKET` as environment variables (no secrets needed);
  - how to create the `production` environment;
  - which button to press first.

**Stage 8: Go live**
- Read the deploy and live-tests runs with you (`gh run view --log`) and fix what fails.
- Put the real numbers into the docs and the status page.

## Section 4 requirements → tests

| Area | Rules and situations | Test location |
|---|---|---|
| Money and checks | paise only, ₹ grouping, tax added or included, discount, round-off, refund, foreign currency | `api/tests/unit/test_money.py`, `test_total_check.py`, `api/tests/property/test_total_check_props.py`, `web/src/lib/money.test.ts` |
| Dates | 03/04 → 3 April, missing, future, ambiguous | `api/tests/unit/test_dates.py` |
| Limits | guest 3, member 25, app 200, test user 300, guest creation rate, refund on abandoned upload | `api/tests/integration/test_limits.py` |
| Duplicates | same photo ("You already added this bill on 3 December"), looks like a repeat | `test_duplicates.py`, plus an e2e test |
| Pipeline | repeated messages, wrong order, slow AI, failing AI, wrong answer, DLQ, worker vs correction | `api/tests/integration/test_worker.py` |
| Photos | blurred, rotated, dark, cut off, very long, two bills, handwritten, not a bill, prompt injection | `test_interpret.py` (fake reader answers), plus the live accuracy set with these images |
| Browser | upload stops, tab closed while reading, two tabs edit | `tests/e2e/*.spec.ts` |
| Security | no sign-in, expired sign-in, another person's bill, photo or export, CSV injection, file content check | `api/tests/integration/test_permissions.py`, `test_csv.py`, `test_file_check.py` |
| Live | 100 at once, faults plus duplicates, accuracy of 40, cost of 100, deletion leaves nothing | `tests/live/` (marked "not tested live yet" until run) |

## Verification

- **Local, every stage:** `make check` runs ruff, mypy strict, pytest with branch coverage, ESLint, Prettier, `tsc`, vitest, OpenAPI and TS freshness, Playwright e2e, axe, visual, Lighthouse, `terraform fmt/validate`, Checkov, shellcheck, actionlint, gitleaks, pip-audit and npm audit.
- **Manual:** `make dev`, then a guest reads a sample photo at 360 px in Chromium.
- **CI:** the `check` workflow is green on a clean clone, seen with `gh run watch`.
- **Live (stage 8):** `deploy`, `live-tests` and `destroy` runs, read through `gh`. Real numbers only.

## When I'll stop and ask you

- **Stage 5:** repo owner and name, for OIDC and the push.
- **Stage 7:** you run `setup.sh` in CloudShell, confirm the AWS emails, add the 3 GitHub variables, then press **deploy**.
- **Any time:** if `setup.sh`'s Bedrock check fails (G3), or anything else that changes cost or features.
- **If I run out of room:** after finishing the current stage, I'll ask you to say "continue".
