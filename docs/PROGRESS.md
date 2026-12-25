# Progress

This file lets a new chat carry on from the repo alone. Read it first, then [PLAN.md](PLAN.md).

## Where we are

| Stage | Status | Notes |
|---|---|---|
| 1. Plan | Done | [PLAN.md](PLAN.md): gaps and choices (G1 to G46), data model, API, screens |
| 2. Design | Done | Every screen on mock data; [design/REVIEW.md](design/REVIEW.md): two review rounds, 202 of 202 checks pass |
| 3. Backend | Done | Python API, worker and janitor; 305 tests; core modules at 100% branch coverage; OpenAPI and web types generated; contract test against the local server |
| 4. Connect | Done | Web app on the real local stack; 37 end-to-end tests at phone and desktop sizes; keyboard; axe clean; 22 visual baselines from the Playwright container; Lighthouse above target on four pages |
| 5. AWS | Done | Terraform, setup and remove scripts, four workflows, live tests; all checked without AWS. Pushed to github.com/nithees-sj/receipt-lens; the `check` workflow passes on a clean runner |
| 6. Harden | Done | Section 4 rule by rule, a probe of the running stack and a security review: 12 rules broken and fixed, each with a test, plus smaller fixes; [TEST-REPORT.md](TEST-REPORT.md) |
| 7. Hand over | In progress | Needs the owner's name for README and RESUME |
| 8. Go live | Not started | Needs the owner to run setup and press deploy |

Next step: finish Stage 7 (README, INTERVIEW, DEMO, RESUME; ask the owner's name), then give the owner the setup steps for Stage 8.

## How to run what exists

- `make help` lists every command. `make install` once, then `make check` runs lint, freshness and all tests.
- Whole app locally: `make dev`. It starts moto (S3, SQS, DynamoDB, Cognito, SSM) with the same resources Terraform will make, the API behind a local copy of the API Gateway sign-in check, five worker processes with the fake reader, and the janitor, then Vite on `http://localhost:5173` forwarding `/api` to port 5200.
- Browser tests: `make e2e` (whole app, phone and desktop), `make design` (every screen and state on mock data), `make visual` (screenshots against `tests/visual/baselines`, in the Playwright container; `make visual-update` after an intended change, then look at the images), `make lighthouse` (production build with the CSP).
- Backend alone: `api/.venv/bin/python -m receipt_lens.local.server --port 5200 --moto-port 5300`. The fake reader has modes for tests: `FAKE_READER_MODE=slow|busy|invalid|wrong`.
- After changing an API route or model: `make openapi` writes `api/openapi.json` and `web/src/api/schema.gen.ts`. `make fresh` fails if either is stale.
- Web app on mock data, no backend: `npm run dev:mock --workspace web`, then open `http://localhost:5173/?scenario=guest`. Scenarios: `guest`, `empty`, `states`, `long`, `error`, `loading`, `limit`, `slow`, `upload-stops`, `measured`, `guests-full`. Add `&session=guest` or `&session=member` to start signed in.
- Design review (screenshots, axe, overflow): `npm run design --workspace tests`. README screenshots: `npm run screenshots --workspace tests`.
- Web checks: `npx tsc -b`, `npx eslint . --max-warnings 0`, `npx prettier --check .`, `npx vitest run` (all in `web/`).
- Sample bills: `.tools/uv-venv/bin/uv run --project api python -m tests.bills.generate`; tests: `.tools/uv-venv/bin/uv run --project api pytest tests/bills tests/fonts`.
- AWS pieces, without AWS: `make lambda` builds the arm64 zip; `make lambda-check` runs the same code in AWS's python3.14 Lambda image against moto and sends one guest bill all the way through; `make infra-check` runs terraform fmt, validate and `terraform test` (a mock apply that checks the CSP, roles, queue, alarms and Bedrock permissions), the CloudFront function's tests and Checkov; `make setup-check` runs `setup/setup.sh` and `remove.sh` with the AWS CLI against moto; `make scan` runs gitleaks over the whole history, shellcheck, actionlint, pip-audit and npm audit. `make tools` fetches the pinned Terraform and scanners into `.tools/`; the AWS CLI v2 is expected on the PATH or in `.tools/awscli`.
- Live tests against the local stack (checks the tests, not Bedrock): `PYTHONPATH=api/src:. api/.venv/bin/python -m tests.live.try_locally load faults accuracy cost deletion`.

## Notes for later stages

- Not tested live yet (needs the AWS account), each proved only by a deploy or the live tests:
  - Bedrock: the call itself (botocore Stubber only), `toolChoice` naming the tool (G5), whether the Free plan allows the global inference profile (G3; `setup.sh` checks first and stops if not), real reading accuracy, time and token cost.
  - Sign-in: the API Gateway JWT authorizer (copied locally with pyjwt against moto's keys); Cognito email delivery, confirmation and reset codes (moto accepts any code); `RevokeToken` on sign-out (moto lacks it and logs a traceback; the app clears the session either way); the Lite tier setting.
  - Storage: the presigned POST policy (moto does not enforce POST policy conditions), the `tagging` field being applied to guest photos, the 1-day lifecycle rule, S3 events to SQS in AWS, CORS from the CloudFront address.
  - CloudFront: the origin secret header, `CloudFront-Viewer-Address` reaching the API through the managed AllViewerExceptHostHeader policy (the API logs a warning and falls back to the connection address if it does not), the app-routes function on `cloudfront-js-2.0`, the security headers, the 10-second status cache.
  - IAM: the deploy policy and the boundary being enough for Terraform and the app (no IAM in moto's evaluation here); the OIDC trust with a real GitHub token and the `repo:OWNER@ID/REPO@ID` subject form; Budgets emails.
  - Lambda: the arm64 zip in the real runtime (`make lambda-check` runs the same code on x86_64 in AWS's image), SQS maximum concurrency 5, X-Ray traces, DynamoDB TTL, the alarms.
- Changes from the plan, made in Stage 3: a missing or malformed `If-Match` is a 400 with `field: header.if-match` (not 428), so every refusal of a bad request is one shape. Details sent as anything but JSON get 415. API Gateway's own 401 body (`{"message":"Unauthorized"}`) cannot be changed, so the OpenAPI file documents both 401 shapes. `openapi-fetch` was dropped: the hand-written client in `web/src/api/client.ts` uses the generated types and adds the plain-English error handling.
- Logs: `observability.log_failure` logs an error's type and code frames only, never its message, because messages from boto3 or Pydantic can quote bill contents. Use it instead of `logger.exception`.
- Coverage follows the local server into its own process (`patch = ["subprocess"]` in `pyproject.toml`), so `local/server.py` is measured by the contract test.
- CloudFront's Content-Security-Policy is built by Terraform from `web/csp.json` (OUTSIDE becomes the photo bucket's regional host and Cognito's endpoint); `infra/tests/settings.tftest.hcl` checks the exact string. The two style hashes allow the two `<style>` elements React Aria adds; `web/csp.test.ts` fails if a React Aria upgrade changes them.
- Signed photo links and upload forms name the bucket's regional host (`bucket.s3.ap-south-1.amazonaws.com`). boto3 on its own names the global host, which can redirect for a day after a bucket is made and does not match the CSP; `aws.s3_endpoint()` sets the regional endpoint and `test_aws.py` checks it.
- Changes from the plan, made in Stage 5: app roles are named `receipt-lens-app-*` (not any `receipt-lens-*`), so the deploy role can never touch itself; the AWS workflows (deploy, live-tests, destroy) share one concurrency group and `check` has its own, so a push cannot cancel a waiting deploy; the archive provider is not used, because `build_lambda.sh` makes a deterministic zip (same source, same hash); a budget that already exists is left as it is on a second `setup.sh` run; the deploy role reads Terraform outputs, so the live tests and destroy need no extra settings.
- Pillow 13.0.0 has advisory GHSA-rr9w-vmjp-9cg9 (a crash in ImageMath on a crafted TIFF) with no fixed release yet. Not reachable: nothing uses ImageMath, and `photo_check` opens only JPEG, PNG and WebP, each with its own decoder only (tested). `make scan` ignores that one advisory with the reason; remove the exception when Pillow ships the fix.
- The live cost test reads the Nova 2 Lite prices from `tests/live/prices.json`: $0.35 input and $2.95 output per million tokens, from the AWS Price List API, checked 25 Dec 2026 (source and usage types in the file). Check them again before a live cost run.
- Local only: moto's Cognito does not answer the browser's CORS check, so local runs send sign-in calls through Vite at `/local-sign-in/`. In AWS the browser calls Cognito directly. Sign-up and reset codes are not checked by moto: email delivery and code checks are not tested live yet.
- Lighthouse (mobile, simulated throttling, local production build with the CSP, median of 3): start 97/100/100, LCP 2.6 s, CLS 0; sign-in 96/100/100, CLS 0; privacy 97/100/100, CLS 0.039; behind the scenes 96/100/100, CLS 0.065. LCP is 2.5 to 2.8 s; the brief sets no LCP target. These are local numbers, not the live site's.

- The mock in `web/src/mocks/` follows the real API's names and error codes; keep them in step when either changes. The design review and visual baselines use it.
- The main chunk is about 560 kB (178 kB gzipped). If live LCP is well above 2.5 s, pre-render the start page or split the signed-in shell.
- Stage 8: `docs/screenshots/design-preview/` shows the mock build with sample data. Replace with live screenshots and say so in the README until then.
- `exactOptionalPropertyTypes` is off in `web/tsconfig.app.json`: React Aria's prop types reject `undefined` for optional props under it (40 errors). `strict` and `noUncheckedIndexedAccess` stay on.

## Decisions made with the owner

- Commits use the GitHub noreply address, set in this repo only (G2). Never write the owner's personal email anywhere in the repo.
- Extras approved: "Use a sample photo", "Accept as it is", "Forgot password" (G10, G11, G12).
- The owner's alert email is typed into `setup/setup.sh` in CloudShell and goes only to AWS (G25).

## Owner details still blank

- GitHub repo (owner/name): ask at stage 5.
- Name for README and RESUME: ask at stage 7.

## Rules that bind every stage

These come from the owner's brief. Keep them.

**Working rules**
- Follow the stages in order. Stop only for a step the owner must do in AWS or GitHub, or a decision that changes cost or features.
- End each stage by running every check that applies, fixing what fails, committing, updating this file and reporting: what works, what ran, what's left, and a few interview lines.
- Say something works only if it ran in this session and was seen to work. Never invent a number, screenshot or test result. Never delete, skip or weaken a test to make it pass.
- Anything needing the owner's AWS account stays "not tested live yet" until a live run proves it.
- Build only what is listed. Other ideas go in [LATER.md](LATER.md).
- Push only to the owner's named repo.

**AWS account**
- AWS Free plan, credits only, ap-south-1 only. Treat cost as a hard limit. Nothing charged by the hour: no NAT gateway, load balancer, always-on server, customer-managed KMS key or Secrets Manager secret.
- No WAF on CloudFront. No reserved or provisioned concurrency. The worker is capped by SQS maximum concurrency (start at 5).
- Model: `global.amazon.nova-2-lite-v1:0`, kept in configuration.
- GitHub OIDC `sub` for this repo: `repo:OWNER@OWNER_ID/REPO@REPO_ID:environment:production`. Read both IDs from `https://api.github.com/repos/OWNER/REPO`.

**Design**
- Carbon-copy bill book. Paper colour shows state: white done, yellow waiting or reading, pink needs your check or failed. Yellow and pink are used for nothing else.
- Colours: Paper `#FFFFFF`, Desk `#E9EDF5`, Carbon blue `#22348F`, Ink `#1B2136`, Copy yellow `#FCE9A3`, Copy pink `#F8D0DA`, Stamp green `#17734A` (only the "Adds up" stamp).
- Type: Schibsted Grotesk everywhere, tabular digits in number columns. Sometype Mono only inside the clean copy of a bill. Both self-hosted from Fontsource.
- Left-aligned ledger. Bills list is rows on paper, not cards. Desktop: list left, bill right. Phone: one column, upload button in thumb reach.
- The one memorable moment: the total check. Lines print in under a second the first time; the stamp lands.
- Banned: gradient backgrounds, glow, glass, rows of identical rounded shadowed cards, small all-caps labels above headings, one coloured word in a headline, arrows after button text, emoji icons, fade-in on scroll, stock photos, invented reviews or numbers, placeholder text.
- Quality bar: 360, 768, 1280, 1536 px with no sideways scroll; loading, empty, error, offline, long names and large amounts designed; full keyboard use with visible focus; WCAG 2.2 AA contrast; 44 px targets; 200% text; reduced motion; colour never the only sign. Lighthouse mobile: performance at least 90, accessibility 100, best practices at least 95, CLS under 0.1. Two rounds of screenshot review at 360 and 1280.
- Words: plain English, sentence case. A button says what it does; the message after it uses the same word. Errors say what happened and what to do next.

**Code**
- Web: React, strict TypeScript, Vite, design values as CSS variables in one place, React Aria for dialogs, menus and tabs.
- Backend: Python 3.14, type hints, Pydantic, Powertools. OpenAPI generated from code; web types generated from it.
- Terraform latest stable, exact pins, S3 state with `use_lockfile`, tag `Project = receipt-lens`.
- Ruff, mypy strict, ESLint, Prettier, terraform fmt all clean. No dead code or leftover TODOs.
- Sample bills drawn by code for invented shops in Indian cities, then aged. Never a real person's bill.

## Log

- 24 Dec 2026, Stage 1: checked the workspace and the current AWS, GitHub and Terraform docs; wrote PLAN.md; set up git.
- 24 Dec 2026, Stage 2: design tokens, components and all screens; mock API with scenarios; sample bill generator with 8 guest, 4 try and 2 edge photos; design review in two rounds (found and fixed a session-on-reload bug and a desktop list overflow bug); curated design-preview screenshots.
- 25 Dec 2026, Stage 3: backend in Python 3.14 with Powertools and Pydantic: API (every route in PLAN.md), worker (claim, photo check, reader, interpret, repeat, shop rule, one-transaction finish), janitor; Bedrock reader with one re-ask; fake reader for local runs; moto dev server and local API adapter; Makefile. Checks: ruff and mypy strict clean; 305 pytest tests pass (unit, Hypothesis property, moto integration, Schemathesis contract, sample bills, fonts); branch coverage 95% overall and 100% on money, dates, total_check, states, limits and auth (`make coverage-core` fails below 100); 46 vitest tests pass. The contract test found and fixed: validation answering before the sign-in check, a crash on a body that is not text, a 500 on non-JSON details, and the local adapter refusing some methods. A review of the logs found `logger.exception` could write bill text from error messages; replaced with `log_failure`.
- 25 Dec 2026, Stage 4: web app on the local stack; e2e suite (guest read, same photo twice, not a bill, guest limit, correction changes spending, CSV, accept as it is, two tabs, slow network, connection lost mid-upload, tab closed before the upload was reported, back button, sign-up, sign-in, reload, forgot password, account deletion, keyboard-only main task, axe on every screen with real data); visual baselines; Lighthouse script; `make check` runs everything. Checks: `make check` exit 0 with 309 pytest, 52 vitest, 37 e2e (1 skipped by design: keyboard at phone size), 202 design checks, 22 visual, Lighthouse above target. Bugs found and fixed: the CSP blocked React Aria's inline style (now allowed by hash); "Try it now" did not open the bills; a bill read later than others was grouped out of date order; the stamp's first animation frame widened the phone page so the bottom bar went off screen (the design review ran with reduced motion and missed it); the hidden camera menu item took keyboard focus on desktop; the footer took the stretching grid row and jumped down as pages loaded (layout shift up to 1.0, now under 0.07); Behind the scenes grew when its numbers arrived; the local adapter shared Powertools state between threads (now one event at a time, workers in their own processes); moto's Cognito refused the browser's CORS check, so a reload lost the session locally.
- 25 Dec 2026, Stage 5: `api/scripts/build_lambda.sh` (deterministic arm64 zip, 13.6 MiB, without the boto3 the runtime ships); Terraform in `infra/` by area (buckets, queue and dead-letter queue, tables, Cognito Lite with guest and member clients, Parameter Store, three Lambdas with their own roles under the permissions boundary, HTTP API with JWT authorizer and throttles, CloudFront with the app-routes function, 10-second status cache, CSP from `web/csp.json` and security headers, 9 alarms); `setup/setup.sh` and `remove.sh` for CloudShell with the IAM policies in `setup/policies/`; workflows `check`, `deploy`, `live-tests` and `destroy`, every action pinned by commit SHA; live tests in `tests/live/` (load of 100, faults and duplicates, accuracy of 40 with the hard cases, cost, deletion). Checks, all run locally: `make check` exit 0 with 318 pytest (core coverage 100%), 52 vitest, 37 e2e (1 skipped by design), 202 design checks, 22 visual, Lighthouse 96 to 97 / 100 / 100; `make lambda-check` 14 of 14 steps in AWS's python3.14 Lambda image (x86_64) against moto; `terraform validate` and `terraform test` 4 of 4 (mock apply); CloudFront function 2 of 2; Checkov 188 passed, 0 failed, every skip with its reason in `infra/.checkov.yaml`; setup and remove scripts 4 of 4 with the AWS CLI v2 against moto; gitleaks (whole history) no leaks; shellcheck and actionlint clean; pip-audit 0 (1 advisory ignored with reason); npm audit 0. Live tests against the local stack: load 100 of 100 finished in 11.7 s, deletion leaves nothing for a member or an expired guest, faults 4 of 4 meant-to-fail bills finished and 5 of 5 duplicates refused (the fake reader's numbers say nothing about Bedrock). Bugs found and fixed: boto3 signed photo links and upload forms for the global S3 host, which the CSP did not allow and which can redirect for a day after a bucket is made (now the regional host, tested); `setup.sh` looked for policy files under the wrong names (found by its moto test); the deploy check piped `curl` into `grep -q`, which can fail at random under pipefail (found by actionlint); the faults test looked for retries in a field that does not record them. Pillow is now told which decoder to use, so no other decoder sees an upload.
- 25 Dec 2026, Stage 5 fix: the Lambda zip depended on the folder it was built in. `bin/ulid` began with the local venv's path (which holds a username) and every `.pyc` recorded its build path. `build_lambda.sh` now leaves out `bin/` and its RECORD lines, records `/var/task` (where Lambda puts the code) as each module's path, and stops if the build folder's path appears anywhere in the package (it uses the real path, `pwd -P`, so building through a symlinked folder cannot hide one). Checks: the zip built in the project folder and in a copy elsewhere had the same sha256; a compiled module records `/var/task/receipt_lens/money.py`; `make check` passed every step up to `scan`, where shellcheck flagged the new `rm -rf "$out/bin"` (SC2115); after the fix to `"${out:?}/bin"`, `make scan lambda-check` exit 0 (14 of 14 in the Lambda image, no leaks, 0 vulnerabilities).
- 25 Dec 2026, Stage 5 done: pushed to `nithees-sj/receipt-lens` (GitHub's own README commit, which carried the owner's personal email, was replaced with the owner's approval). The first `check` run failed in the cloud job: `make` checked Terraform's download with a `sed` that left three spaces before the file name, which never ran locally because Terraform was already in `.tools/`. Fixed with `awk` and `sha256sum --strict`, tested in a fresh clone; the second run passed all four jobs.
- 25 Dec 2026, Stage 6: tried to break every section 4 rule (TEST-REPORT.md has the table). Broken and fixed, each with a test that failed first: several deletes at once gave one read back several times, bypassing every limit (security review; reproduced 3 reads used → 0); amounts bigger than any bill crashed the worker or the page; "12,34" and decimal commas read as thousands; an unreadable line counted as zero and could pass; a refund with a discount was rejected; the web's minor-unit table lacked CLP, ISK, JOD, TND; "Apr 2026" became 20 April; years before 2000 accepted; Indian-script shop names lost their vowel signs and collided; a category in the wrong case failed the bill; "ZZZ" accepted as a currency; repeats ignored the currency; the "already added on" date used UTC; IPv6 guests could take a new address per session (now counted per /64); a file over 8 MB was called "did not finish uploading". Also: the boundary now allows Amazon Nova models only and Terraform refuses another model id; the deploy role can no longer change an app role's trust policy. Known limits written down (TEST-REPORT.md, LATER.md). `make check` exit 0: 388 pytest (core 100%), 54 vitest, 37 e2e, 202 design, 22 visual, Lighthouse 96 to 97 / 100 / 100, lambda-check 14 of 14, Terraform tests 5 of 5, Checkov 0 failed, setup 4 of 4, scans clean.
