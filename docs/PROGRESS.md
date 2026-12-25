# Progress

This file lets a new chat carry on from the repo alone. Read it first, then [PLAN.md](PLAN.md).

## Where we are

| Stage | Status | Notes |
|---|---|---|
| 1. Plan | Done | [PLAN.md](PLAN.md): gaps and choices (G1 to G46), data model, API, screens |
| 2. Design | Done | Every screen on mock data; [design/REVIEW.md](design/REVIEW.md): two review rounds, 202 of 202 checks pass |
| 3. Backend | Done | Python API, worker and janitor; 305 tests; core modules at 100% branch coverage; OpenAPI and web types generated; contract test against the local server |
| 4. Connect | Not started | |
| 5. AWS | Not started | Needs the GitHub repo name from the owner |
| 6. Harden | Not started | |
| 7. Hand over | Not started | Needs the owner's name for README and RESUME |
| 8. Go live | Not started | Needs the owner to run setup and press deploy |

Next step: Stage 4. Point the web app at the local backend (`make dev`), then Playwright end-to-end tests at phone and desktop sizes, keyboard-only, axe, visual baselines and Lighthouse.

## How to run what exists

- `make help` lists every command. `make install` once, then `make check` runs lint, freshness and all tests.
- Whole app locally: `make dev`. It starts moto (S3, SQS, DynamoDB, Cognito, SSM) with the same resources Terraform will make, the API behind a local copy of the API Gateway sign-in check, the worker with the fake reader and the janitor, then Vite on `http://localhost:5173` forwarding `/api` to port 5200. (Wired to the web app in Stage 4.)
- Backend alone: `api/.venv/bin/python -m receipt_lens.local.server --port 5200 --moto-port 5300`. The fake reader has modes for tests: `FAKE_READER_MODE=slow|busy|invalid|wrong`.
- After changing an API route or model: `make openapi` writes `api/openapi.json` and `web/src/api/schema.gen.ts`. `make fresh` fails if either is stale.
- Web app on mock data, no backend: `npm run dev:mock --workspace web`, then open `http://localhost:5173/?scenario=guest`. Scenarios: `guest`, `empty`, `states`, `long`, `error`, `loading`, `limit`, `slow`, `upload-stops`, `measured`, `guests-full`. Add `&session=guest` or `&session=member` to start signed in.
- Design review (screenshots, axe, overflow): `npm run design --workspace tests`. README screenshots: `npm run screenshots --workspace tests`.
- Web checks: `npx tsc -b`, `npx eslint . --max-warnings 0`, `npx prettier --check .`, `npx vitest run` (all in `web/`).
- Sample bills: `.tools/uv-venv/bin/uv run --project api python -m tests.bills.generate`; tests: `.tools/uv-venv/bin/uv run --project api pytest tests/bills tests/fonts`.

## Notes for later stages

- Not tested live yet (needs the AWS account): the Bedrock call itself (tested with botocore Stubber only), `toolChoice` naming the tool (G5), the presigned POST policy (moto does not enforce POST policy conditions: an upload to another key was accepted locally), the API Gateway JWT authorizer (copied locally with pyjwt against moto's keys), the CloudFront origin header and `CloudFront-Viewer-Address`, DynamoDB TTL, S3 lifecycle, SQS maximum concurrency, Cognito email and password flows, and X-Ray traces.
- Changes from the plan, made in Stage 3: a missing or malformed `If-Match` is a 400 with `field: header.if-match` (not 428), so every refusal of a bad request is one shape. Details sent as anything but JSON get 415. API Gateway's own 401 body (`{"message":"Unauthorized"}`) cannot be changed, so the OpenAPI file documents both 401 shapes. `openapi-fetch` was dropped: the hand-written client in `web/src/api/client.ts` uses the generated types and adds the plain-English error handling.
- Logs: `observability.log_failure` logs an error's type and code frames only, never its message, because messages from boto3 or Pydantic can quote bill contents. Use it instead of `logger.exception`.
- Coverage follows the local server into its own process (`patch = ["subprocess"]` in `pyproject.toml`), so `local/server.py` is measured by the contract test.

- Stage 3: the mock in `web/src/mocks/` follows PLAN.md's API. Keep the real API's names and error codes the same (`duplicate_photo`, `limit_reached`, `version_conflict`, `still_reading`, `guests_full`), or update the mock with it. Biggest shops counts only shops with a positive total.
- Stage 4: Lighthouse mobile on the local production build of the start page measured performance 97, accessibility 100, best practices 100, LCP 2.6 s, CLS 0 (local `vite preview`, not the live site). The main chunk is 560 kB (178 kB gzipped). If LCP stays above 2.5 s with real headers, pre-render the start page or split the signed-in shell.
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
