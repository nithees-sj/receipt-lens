# Design review

The review covers every screen and state of the web app. It runs against the
**mock build**: the real React app, with the API, Cognito and photo storage
replaced by Mock Service Worker (`web/src/mocks/`). It needs no AWS account. A
`?scenario=` URL parameter picks the data, and `?session=guest|member` starts the
browser signed in.

```bash
npm run design --workspace tests                         # all checks, screenshots in docs/screenshots/review/
REVIEW_ROUND=2 npm run design --workspace tests          # write to a separate round folder
npm run screenshots --workspace tests                    # refresh docs/screenshots/design-preview/
```

## What one run checks

The run covers 51 states, listed in `tests/design/states.ts`. Each one is opened
at four widths: 360, 768, 1280 and 1536 px. `bills-open` runs only at the two
desktop widths, so one run is 202 checks.

| Check | Widths | Pass rule |
|---|---|---|
| Full-page screenshot | 360, 1280 | Read by eye. The two rounds below |
| axe scan (WCAG 2.0, 2.1 and 2.2, levels A and AA, plus best practices) | 360, 1280 | No violations |
| Sideways scrolling | 360, 768, 1280, 1536 | `scrollWidth` is not more than the window width |

The states covered:
- Start, including the case where guest sessions are full.
- Sign in, including a wrong password. Create account, confirm code, forgot password.
- Bills:
  - guest, empty, every bill state, very long names and amounts;
  - no match, error, loading, offline;
  - the add menu and the sample picker;
  - an upload in progress, an upload read, an upload refused by the read limit, and an upload that keeps stopping.
- One bill:
  - adds up, tax included, off by ₹12, refund, US dollars;
  - reading, possible repeat, ambiguous date, two bills on one photo;
  - failed (bad file), failed (can try again), not a bill, accepted as it is;
  - editing, the delete dialog, zoomed in, a bill that does not exist.
- Spending: normal, many months, no bills, error, the table view.
- Behind the scenes, with nothing measured yet and with example values.
- Account for a guest and for a member, and the delete dialog.
- Privacy and Not found.

Screenshots use reduced motion, so the print-in and stamp animations are not
in them.

## Round 1

On the first run, 152 of 202 checks passed. Reading the failures and the
screenshots turned up the problems below.

| # | Finding | Fix |
|---|---|---|
| 1 | **Real bug.** After a page reload, the stored session was dropped and every private page fell back to Start with "Your session has ended". React runs a child's effects before its parent's, so the first query went out before the session provider had given the API client its token source. The request had no token, got a 401, and the 401 ended the session. | The token source is connected when the session module loads (`web/src/auth/session.tsx`), not in an effect. Only the "ended" callback still waits for the provider. |
| 2 | axe `aria-prohibited-attr`: loading placeholders put `aria-label` on a plain `div`. | They are `role="status"` regions with visually hidden text, such as "Loading your bills". |
| 3 | The error states were captured while still loading, because queries retry twice before showing an error. | The checks wait for the error message. Two retries stay, since they cover a brief network drop. |
| 4 | The test helpers for upload states waited for the wrong text. | Corrected the waits. The app was right: once a photo has a bill, it shows as a row in the list with its progress, not in the "Adding photos" panel. |

Once those were fixed, the private screens rendered for the first time. Round 1
then continued on 202 checks: 28 axe failures, 15 overflow failures and 12
timeouts.

| # | Finding | Fix |
|---|---|---|
| 5 | Every page scrolled sideways at 360 px for members. The header text "Signed in · 25 reads left today" made the page 372 px wide. | On phones the header says only "25 reads left". |
| 6 | Filters took four rows on a phone. On desktop, "All months" and "All categories" broke onto two lines inside the narrow list column. | A **Filters** button beside the search opens the three filters, with visible labels. The button shows how many filters are on ("Filters · 2"), and there is a "Clear filters" button. It starts open when the URL already has filters. |
| 7 | Bill page, phone: the stamp pushed the total amount onto its own line. | The total row is a grid. When the clean copy is narrower than 25 rem (a container query), the stamp moves to its own row under the total. |
| 8 | Bill page: the photo frame had a fixed height, so a portrait photo sat between large dark bands. | The frame takes the photo's own shape, turned when the photo is rotated, up to 70% of the screen height. |
| 9 | Bill page: the photo came first and pushed the clean copy below the fold, and the previous and next arrows wrapped onto their own row. | The clean copy comes first, since it is the result. The photo follows as evidence, and the copy and photo sit side by side when the pane is at least 46 rem wide (a container query), so they can be compared. The arrows share a top row with "All bills" on phones and "Bill 4 of 8" on desktop. |
| 10 | The sample picker thumbnails were 600 px tall. The `height` attribute won over the CSS `aspect-ratio`. | `height: auto` on the image. |
| 11 | axe `heading-order`: day headings and "Adding photos" were `h3` under the page `h1`. | They are `h2`. |
| 12 | axe `page-has-heading-one`: a missing bill on a phone showed no `h1`. | `ErrorState` takes a heading level. The bill page uses level 1. |
| 13 | Spending: a refund-only shop (−₹1,698.00) was listed under "Biggest shops", and a negative category drew a 2 px sliver of a bar. | Biggest shops counts only shops with a positive total (also written into `docs/PLAN.md`). Categories at zero or below show the amount and no bar. |
| 14 | A failed upload offered "Try again" even when a retry cannot help (limit reached, duplicate photo). A sample photo was named "Photo 1". | Each upload records whether a retry can help. Sample photos are named "Sample photo: Nandini Fruits and Vegetables". |

## Round 2

On the first run, 201 of 202 checks passed.

| # | Finding | Fix |
|---|---|---|
| 15 | axe `target-size` on the footer's Privacy link at 1280 px. A hit test showed the cause was **a real layout bug**, not the link's size. The desktop bill list was meant to scroll inside its own column. Its grid had three rows, but without the "Adding photos" panel there are only two children, so the list landed in a row sized to its content. It never scrolled internally and spilled out over the footer. | The list column is a flex column whose scroll area fills the space left. A `--header-height` token keeps the column exactly one screen tall. Footer links also get vertical padding, for a 24 px target. |
| 16 | The editor beside the photo cut item names to five letters ("Noteb"). | Editor rows reflow by the form's own width (a container query). Below 34 rem, each item name gets a whole row. |
| 17 | The steps on Behind the scenes rendered as "1 ." with a gap. | The list markers are styled. |

**Final run: 202 of 202 checks pass.** axe found no violations at 360 or 1280
px, and no page scrolls sideways at any of the four widths.

## Lighthouse, start page, local production build

Run once during this stage to see whether the bundle size needs action now.
This is **not** the live site. It is `vite preview` on this machine, without
the CloudFront security headers, using Lighthouse 13.9.1's simulated mobile
throttling.

| Performance | Accessibility | Best practices | FCP | LCP | TBT | CLS |
|---|---|---|---|---|---|---|
| 97 | 100 | 100 | 0.8 s | 2.6 s | 10 ms | 0 |

## Still open

- **LCP 2.6 s and the main chunk.** The main JavaScript chunk is 560 kB (178 kB
  gzipped): React DOM, React Aria, React Router and TanStack Query. The start
  page renders only after that chunk runs. Stage 4 runs Lighthouse on every
  page with the real headers. If the start page stays above 2.5 s, the options
  are to pre-render it at build time or to split the signed-in shell into its
  own chunk.
- The full-page phone screenshots show the fixed tab bar part-way down the
  page. That is how full-page capture works, not a layout fault. The curated
  screenshots are taken at phone screen size instead.
- Not covered yet:
  - motion, since screenshots use reduced motion;
  - manual screen reader passes;
  - real phone photos (stage 8);
  - the keyboard-only main task (stage 4).
