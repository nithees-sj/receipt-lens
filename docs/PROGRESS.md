# Progress

This file lets a new chat carry on from the repo alone. Read it first, then [PLAN.md](PLAN.md).

## Where we are

| Stage | Status | Notes |
|---|---|---|
| 1. Plan | Done | [PLAN.md](PLAN.md): gaps and choices (G1 to G46), data model, API, screens |
| 2. Design | Not started | |
| 3. Backend | Not started | |
| 4. Connect | Not started | |
| 5. AWS | Not started | Needs the GitHub repo name from the owner |
| 6. Harden | Not started | |
| 7. Hand over | Not started | Needs the owner's name for README and RESUME |
| 8. Go live | Not started | Needs the owner to run setup and press deploy |

Next step: Stage 2. Build the design system, every screen backed by MSW fixtures, and the sample bill generator.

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
