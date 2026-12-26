# Test report

What was tested, what really happened, and what is not tested yet. Every result here came from a run that was seen. Nothing that needs the AWS account has run yet: those lines say "not tested live yet".

## How to run the tests again

| What | Command |
|---|---|
| Everything that needs no AWS | `make check` |
| Only the fast part (lint, types, unit and integration tests) | `make check-fast` |
| The live tests, against AWS | the `live-tests` workflow (one button) |
| The live tests, against the local stand-ins, to test the tests | `PYTHONPATH=api/src:. api/.venv/bin/python -m tests.live.try_locally load deletion faults` |

## Latest results

### `make check` on this computer, 25 December 2026, after the Stage 7 test fix: passed (exit 0)

| Check | Result |
|---|---|
| ruff (lint) and mypy (strict types, 79 files) | clean |
| pytest: unit, property, integration and contract tests | 388 passed |
| Branch coverage | 95% overall; 100% of the money, dates, total check, states, limits and sign-in modules (241 statements, 58 branches) |
| vitest (web logic and the session) | 55 passed |
| Playwright end-to-end, phone and desktop | 37 passed, 1 skipped on purpose |
| Design review (every screen and state at 360, 768, 1280 and 1536 px, with axe) | 202 passed, 7 skipped on purpose; zero accessibility problems |
| Screenshot comparison | 22 passed |
| The Lambda zip inside AWS's Lambda image, against the AWS stand-in | 14 of 14 steps |
| Terraform format, validate and tests | 5 of 5 tests passed |
| Checkov | 188 passed, 0 failed, 6 skipped with written reasons |
| `setup.sh` and `remove.sh` with the real AWS CLI against the stand-in | 4 passed |
| Secret scan (gitleaks, whole history), shellcheck, actionlint | clean |
| Package scans | pip-audit: 0 (1 advisory ignored with its reason); npm audit: 0 |

Lighthouse, mobile, on the production build served on this computer (median of 3):

| Page | Performance | Accessibility | Best practices | LCP | CLS |
|---|---|---|---|---|---|
| / | 97 | 100 | 100 | 2.6 s | 0 |
| /sign-in | 96 | 100 | 100 | 2.8 s | 0 |
| /privacy | 97 | 100 | 100 | 2.5 s | 0.039 |
| /behind-the-scenes | 96 | 100 | 100 | 2.6 s | 0.065 |

These are local numbers. The live site's numbers are not measured yet.

### GitHub Actions

The `check` workflow runs the same checks on a clean copy of the repo for every push. The last run seen, [51805721705](https://github.com/nithees-sj/receipt-lens/actions/runs/51805721705) for commit `7beb286` (Stage 7, 25 December 2026, after the fix below), passed all four jobs: lint and unit tests; end-to-end, design review and Lighthouse; the visual comparison; and the Lambda image, Terraform, setup scripts and scans. On 26 December 2026 every commit message was rewritten to drop one line; the files did not change but the commit ids did, so the run pages show the earlier ids (`e391d1d` for `7beb286`, `3e90777` for `e65c765`).

A failed run, found and fixed: [51802561434](https://github.com/nithees-sj/receipt-lens/actions/runs/51802561434), for commit `e65c765` (a change to the docs only), failed three account tests at phone and desktop sizes. The tests followed a link and typed the email at once, while React was still showing the previous screen: navigations render as transitions, the next screen's code loads on demand, and both screens have an Email field. The typing went into the old screen, the new one appeared empty, and the form refused to send. Reproduced on this computer under the CI settings (3 failures in 114 test runs), from the Playwright trace: the filled field belonged to the screen rendered first after the page load. Fixed in the tests, which now wait for the new screen's heading before typing and for sign-out to finish before leaving the page; the same stress run then gave 111 passed, 3 skipped on purpose, 0 failed. The trace also showed sign-out waiting for Cognito before ending the session in the browser, so a tab closed during sign-out stayed signed in. The session now ends first (`session.test.tsx`, which failed before the change). The workflow's failure uploads pointed at folders Playwright does not write to, which is why that run kept no traces; they now upload `.playwright/`.

### The live tests, run against the local stand-ins

This only tests the tests: the fake reader knows only the sample photos, so these numbers say nothing about Bedrock. Run on 25 December 2026 (Stage 5).

| Test | Result |
|---|---|
| load (100 bills at once) | 100 of 100 finished in 11.7 s; none lost, none counted twice. Run again on 25 December 2026 at the end of Stage 7: 100 of 100 in 6.9 s, none read twice |
| faults (every fifth AI call failing once, duplicate messages) | 4 of 4 meant-to-fail bills finished; 5 of 5 duplicates refused |
| deletion | nothing left for a member or an expired guest |
| accuracy | not meaningful locally (the fake reader) |
| cost | needs the live token counts |

### The live tests, against AWS

Not tested live yet.

## Section 4, rule by rule: how we tried to break it

Stage 6 went through each rule in section 4 of the brief and tried to break it, in three passes: a probe script against the running local stack, a separate code review that hunted for wrong totals and dates, and an independent security review. "Broken, fixed" means we broke the rule, fixed the code and added a test that failed before the fix and passes now.

### Money

| Rule | What we tried | Result | Proof |
|---|---|---|---|
| Money is whole paise; no floating point | Searched every path an amount takes (the model's text, JSON, DynamoDB, CSV, spending, the browser). Sent a correction with 10.5 paise. | Held. 10.5 is refused; amounts move as integers or as digits in text. | `test_money.py`, `money.test.ts`, probe "fractional amount is refused" |
| An amount larger than any bill | A bill printing "99,99,99,99,99,999.99" on an item line or as the total. | **Broken, fixed.** An item line crashed the worker, which then asked the model again on every retry. A total that big reached the browser as an unsafe number and crashed the page. Now anything over ₹10,000 crore is unreadable and the bill goes to "needs your check". | `test_an_amount_too_big_for_any_bill_goes_to_the_person_and_never_crashes`, `test_an_amount_bigger_than_any_bill_is_a_misread` |
| Commas | "12,34", "10,00" (a European decimal comma), "1,23,4567.00". | **Broken, fixed.** "10,00 + 2,34 = 12,34" was read as ₹1,234.00 and passed. Commas now count only where the Indian or the thousands grouping puts them; anything else is unreadable. | `test_commas_only_count_where_a_grouping_puts_them` |
| A line the model copied but we cannot read | An item of "0.995" rupees (three decimals). | **Broken, fixed.** It counted as ₹0, and the bill was done if the rest was within ₹1. Now the bill always goes to the person with "We could not read the amount on every line". | `test_a_line_that_cannot_be_read_needs_a_check_even_when_the_rest_adds_up` |
| Indian grouping ₹1,23,456.00 | 0, 5 paise, refunds, crores (12,34,56,789.00), JPY and KWD. | Held. | `money.test.ts` |
| Other currencies' minor units | CLP, ISK, JOD and TND in the browser. | **Broken, fixed.** The browser had a shorter table than the API: CLP 1,200 showed as "CLP 12.00", 1.250 JOD as "JOD 12.50". Both tables now follow ISO 4217, and a test fails if they ever differ. | `test_the_web_uses_the_same_minor_units`, `money.test.ts` |
| The total check, ₹1 allowance, tax added or included | 100 paise off against 101; tax both ways; discount and round-off signs; empty items; Hypothesis over thousands of random bills. | Held. | `test_total_check.py`, `test_total_check_props.py` |
| A refund with a negative total | A credit note: items −₹1,000, discount ₹100, total −₹900. The same with tax printed as +50 or −50. | **Broken, fixed.** A correct refund with a discount was rejected (off by ₹200). For a refund, tax and charges now make the refund bigger and a discount makes it smaller, whatever sign is printed. A new property test turns any correct bill into its refund and checks that it still adds up. | `test_a_refund_with_a_discount_adds_up`, `test_the_refund_of_any_correct_bill_matches_whatever_signs_it_prints` |
| Neither way adds up: "needs your check" with the exact difference | Wrong totals. | Held. | `test_a_wrong_answer_is_caught_by_the_total_check` |
| Never add different currencies | Spending for a month with INR and USD bills; the CSV. | Held. Spending is per currency and the CSV has a currency on every row and no total row. | `test_spending_counts_done_bills_per_currency` |
| A currency code that does not exist | The model answers "ZZZ". | **Broken, fixed.** The bill was done. A code outside ISO 4217 now gives "currency unclear". | `test_a_currency_code_that_does_not_exist_is_unclear` |

### Dates

| Rule | What we tried | Result | Proof |
|---|---|---|---|
| 03/04/2026 is 3 April | DD/MM, 2-digit years, 04/25/2026, 31/02, 29/02/2025. | Held. Impossible days and MM/DD go to "needs your check"; nothing is guessed. | `test_dates.py` |
| A missing or future date needs a check | Missing; tomorrow in India around midnight. | Held. "Future" means after today in India. | `test_dates.py` |
| A month and a year with no day | "Apr 2026", "November 2026", "dec2026". | **Broken, fixed.** "Apr 2026" became 20 April 2026 (the "20" of the year was taken as the day) and the bill was done. Now it needs a check. | `test_a_month_and_year_without_a_day_needs_a_check` |
| A time after the date | "03/04/2026 14:32". | Was safe but noisy (it needed a check). The time is now left out. | `test_a_time_after_the_date_is_left_out` |
| A year before 2000 | "01/01/0026". | Was accepted, and the browser showed it as 1926. Now it needs a check, and the browser no longer moves years 0 to 99 into the 1900s. | `test_a_year_before_2000_is_a_misread`, `dates.test.ts` |

### Categories

| Rule | What we tried | Result | Proof |
|---|---|---|---|
| The model suggests one of eight categories | The model answers "food" or "Electronics" (or a bill prints an order to use one). | **Broken, fixed.** The answer failed validation, the model was asked again, and the whole bill failed. Now case does not matter and anything outside the list becomes Other. | `test_a_category_in_another_case_or_outside_the_list_never_fails_the_bill` |
| A person's correction is used for that shop from then on | Shop names in Indian scripts: "राम मेडिकल" and "रोम मेडिकल", "गुप्ता स्टोर" and "गुप्त स्टोर", a Tamil pair. | **Broken, fixed.** Vowel signs were dropped, so two different shops became one: one shop's category went to the other, and they could be called repeats. Marks are now kept. | `test_shop_names.py`, `test_a_category_the_person_chose_is_used_for_that_shops_next_bills` |

### Limits

| Rule | What we tried | Result | Proof |
|---|---|---|---|
| A guest has 8 sample bills and 3 reads | A 4th read. | Held. "You have used the 3 free reads in this guest session. Create an account to read 25 bills a day." | `test_a_guest_has_three_reads_for_the_whole_session`, probe |
| A member has 25 a day, the app 200 a day | Limits set low in tests; the reset at midnight in India; the load-test account outside the app's 200. | Held. | `test_limits.py` |
| A limit cannot be passed | Several "delete" requests for one unfinished upload at the same moment (found by the security review). | **Broken, fixed.** Each request gave the read back again, so a guest or member could reset every counter, the app's included, and read without limit. The read now goes back only in the same transaction that deletes a bill still waiting for its photo, so it goes back once. The same fix covers a delete racing the worker or the janitor. | `test_deletes_sent_at_the_same_moment_give_one_read_back_once`, `test_a_delete_that_loses_the_race_to_the_worker_gives_nothing_back` |
| The limit is checked before any AI call | Reads are counted when the upload form is made, in the transaction that creates the bill. | Held. | `test_a_refused_bill_leaves_no_trace` |
| A limit reached is said plainly and the rest keeps working | After the limit: the list, account, a correction, spending, CSV and delete. | Held. All answered normally. | probe "after the limit" |
| Guests and their data are deleted after 24 hours | The janitor; reads that filter out expired guests before the janitor runs. | Held. | `test_the_janitor_removes_guests_whose_24_hours_are_up`, `test_an_expired_guests_bills_are_hidden_even_before_the_janitor_runs` |
| Guest creation is rate-limited | Per address and for the whole app. IPv6 visitors using a new address each time. | **Weak, fixed.** One phone or home has a whole IPv6 /64 network, so counting single addresses did not limit it. IPv6 visitors are now counted per /64. | `test_guest_limits_count_an_ipv4_address_or_an_ipv6_network`, `test_guest_sessions_are_limited_per_address_and_for_the_whole_app` |

### Situations the app must handle

| Situation | What we tried | Result | Proof |
|---|---|---|---|
| Blurred, rotated, dark, cut off, very long, two bills, handwritten, not a bill | Locally: what the app does with each answer from the model (the fake reader). | Held locally. How well the real model reads these photos is not tested live yet: the live accuracy set has each of them. | `test_interpret.py`, `test_a_photo_of_two_bills_needs_a_check`, `test_a_photo_that_is_not_a_bill`; live: `tests/live/bills.py` |
| A file that is not a photo | SVG with a script, PDF, HTML, a JPEG start followed by HTML, a cut-off JPEG, a 30,000 × 30,000 PNG "decompression bomb", GIF, an empty file, a file over 8 MB. | Held: all nine failed as "not a photo we can read" and the model never saw them. One wrong message fixed: a file over 8 MB was called "did not finish uploading". (In AWS, the upload form refuses it first.) | `test_a_file_that_is_not_a_photo_fails_without_reading` (9 cases), probe |
| Tax included, tax added, discount, round-off, refund, foreign currency | See Money. | Held, with the refund fix above. | as above |
| The same photo twice: "You already added this bill on 3 December" | The same file again; a guest adding one of their samples. | **Broken, fixed.** The browser took the date from the UTC time, so a bill added between midnight and 05:30 in India showed the day before. It now shows the API's message, which uses the day in India. | `test_the_same_photo_twice_is_refused_before_a_read_is_used`, e2e `guest.spec.ts` |
| A different photo with the same shop, date and total: "This looks like a repeat" | The same shop, date and total in another currency. | **Broken, fixed.** It was called a repeat; the currency must now match too. | `test_a_second_photo_of_the_same_bill_is_flagged_as_a_likely_repeat`, `test_the_same_shop_date_and_total_in_another_currency_is_not_a_repeat` |
| An upload that stops halfway | Delete before the photo arrives; a fresh upload form; the janitor's sweep. | Held: the read goes back once. | `test_the_janitor_removes_uploads_that_never_arrived_and_gives_the_read_back`, e2e |
| A tab closed while bills are being read | Close, reopen. | Held. | e2e |
| The same bill edited in two tabs | The second save, from an older version. | Held: refused with the newer bill to review. | `test_two_tabs_saving_the_same_bill`, e2e |
| Printed text that gives orders to the AI | Read the prompt and the answer's path: what could an injected line change? | Held in code: the answer has no state field, the state is worked out from the checks, categories and photo notes are fixed lists, absurd amounts are now unreadable. Limit: a bill whose printed numbers add up to an injected total is still done, because it adds up. The live accuracy set has an "instructions on the bill" photo: not tested live yet. | `test_interpret.py`; live: `tests/live/bills.py` |

### Security and privacy (section 7)

| Rule | What we tried | Result | Proof |
|---|---|---|---|
| Every private request needs a valid sign-in | No token, an ID token, a token without a user, every route. | Held. | `test_permissions.py` |
| One person cannot reach another's bills or photos | Another person's bill on every route, in lists, polling by id, spending, CSV; bill ids such as `../../me`, `%00`, 300 characters. | Held: "not found", or refused as a bad request. Never a crash. | `test_permissions.py`, probe |
| Private storage, 5-minute photo links, upload only images up to 8 MB | Read the signed form: exact key in the person's own folder, `image/jpeg` only, 1 byte to 8 MB, 5 minutes, guest tag. | Held locally. moto does not enforce form conditions, so AWS enforcing them is not tested live yet. | `test_bills_api.py`, probe |
| Hostile corrections | 201 items, a 201-character shop name, an amount over the maximum, 31 February, "inr", an unknown category, extra fields `state` and `userId`, a missing or odd `If-Match`. | Held: all refused in plain words, nothing echoed back. | `test_an_invalid_correction_is_refused_without_echoing_it`, probe |
| CSV cells starting with = + - @ | Those, tab and CR, and the same after leading spaces. | Held; leading spaces are now covered too. | `test_csv_export.py` |
| One IAM role per function; least privilege | Security review of `infra/permissions.tf` and the setup policies. | Held. The boundary allowed every Bedrock model: now Amazon Nova only, and Terraform refuses another model id. The deploy role can no longer change an app role's trust policy. | `infra/tests/settings.tftest.hcl` (`only_nova_models`) |
| Strict CSP and security headers | Terraform builds the header from `web/csp.json`. | Held. Live headers are checked by the deploy workflow's smoke test: not tested live yet. | `website_headers` Terraform test |
| No secrets, no personal data in logs | Log calls reviewed; gitleaks over the whole history. | Held. | `make scan`, `test_a_missing_viewer_address_is_logged_without_the_address` |
| Deleting an account removes everything | During a read; twice; after a token is still valid. | Held. | `test_account.py`, live `deletion` test |

## Security review: findings and what we did

An independent review read the whole repo. It found no way to reach another person's data.

| Finding | Severity | What we did |
|---|---|---|
| Deletes sent at once gave one read back several times | High | Fixed (see Limits). |
| One IPv6 visitor could start many guest sessions | Medium | Fixed: counted per /64. |
| The boundary allowed every Bedrock model | Low | Fixed: Nova only. |
| The deploy role could change an app role's trust policy | Low | Fixed: removed. |
| The daily pool of 200 reads can be used up on purpose: by starting bills and never sending the photo (each read is held for up to an hour, until the janitor gives it back) or by sending files that are not photos (the read is not given back) | Medium | Known limit. The pool is there to cap cost, and someone sending real photos uses it up the same way. It refills at midnight. |
| One throttle (20 requests a second) is shared by everyone | Medium-low | Known limit. A per-visitor limit needs AWS WAF, which cannot be attached to CloudFront on this kind of account (and costs money every month). |
| An upload form can be used again for 5 minutes, after the photo was read | Low | Known limit. Only the owner sees the new file, and the model never does. |
| The Cognito default email sender sends at most 50 emails a day | Low | Known limit, written in the plan (G13). |
| A member who deletes their sign-in straight through Cognito, not the app, leaves their bills behind | Low | Known limit. The app's "Delete my account" removes everything. |
| The `production` environment has no branch rule | Low | Covered by the hand-over steps: allow only `main`. |

## Not tested yet

Everything that needs the AWS account. The full list, by area, is in [PROGRESS.md](PROGRESS.md) under "Not tested live yet". The live tests that will prove them are in `tests/live/`: 100 bills at once, faults with duplicate messages, accuracy on 40 bills, the cost of 100 bills, and deletion.
