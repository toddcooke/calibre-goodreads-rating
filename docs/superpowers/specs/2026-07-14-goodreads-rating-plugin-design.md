# Goodreads Average Rating — Calibre Plugin Design

**Date:** 2026-07-14
**Status:** Approved
**Target environment:** Calibre 9.8 on macOS (minimum supported: Calibre 5.35)

## Goal

A Calibre GUI plugin that fetches the Goodreads *community average* rating
(e.g. 4.23) for books in the library and stores it in a numeric custom column,
on demand via a toolbar button.

## Decisions (from brainstorming)

| Question | Decision |
|---|---|
| Which rating | Goodreads community average (public book page value) |
| Update flow | On-demand toolbar button; no scheduling |
| Book matching | Goodreads identifier first, ISBN fallback; then (v1.1) title/author search with a confidence gate; unmatched books reported |
| Column format | Float custom column `#goodreads_rating`, displayed to 2 decimals |
| Data source | Scrape goodreads.com book pages (the public API no longer exists) |

## User experience

- Toolbar button ("Goodreads Rating", star icon) with a dropdown menu:
  - **Update selected books** — also the default action when clicking the
    button itself. If no books are selected, show an info message and do
    nothing.
  - **Update all books**
- Work runs as a background `ThreadedJob`: visible in Calibre's Jobs panel,
  cancellable, Calibre remains usable.
- On completion, a summary dialog reports counts: updated / skipped (no
  Goodreads ID or ISBN) / failed, with per-book detail in the job log.
- First run: the plugin creates the `#goodreads_rating` column via
  `CreateNewCustomColumn` (verified present in Calibre 9.8) with
  `datatype='float'`, heading "Goodreads Rating", display format `{:.2f}`.
  Calibre requires a restart after column creation; the plugin informs the
  user and does not fetch until the column exists.
- If the column is deleted later, the plugin detects this and re-offers
  creation.

## Plugin structure

Standard Calibre ZIP plugin. Source layout in the repo:

```
goodreads_rating/
  __init__.py    # InterfaceActionBase wrapper: name, version, min calibre 5.35
  ui.py          # InterfaceAction: toolbar/menu, column creation, job launch,
                 # completion callback, summary dialog
  worker.py      # Background job body: iterate books, fetch, collect results
  parse.py       # Pure stdlib-only functions: build URLs, extract rating from
                 # HTML, extract Goodreads ID from a redirected URL
  plugin-import-name-goodreads_rating.txt  # empty marker file; makes the ZIP
                 # importable as calibre_plugins.goodreads_rating
```

The toolbar icon is calibre's built-in `rating.png` (the star used for the
rating column) — no bundled icon needed.

Constraint: `parse.py` must not import anything from `calibre` so its tests
run under plain `python3`. `worker.py` takes the fetch function as an
injectable parameter for the same reason (production passes a
`calibre.browser()`-based fetcher; tests pass a fake).

## Data flow

1. **GUI thread (instant):** for the target book IDs, read
   `(book_id, title, goodreads_id, isbn)` from `db.new_api` (identifiers
   field). Hand the list to a `ThreadedJob`.
2. **Worker thread, per book:**
   - Resolve URL: `https://www.goodreads.com/book/show/<id>` if a goodreads
     identifier exists, else `https://www.goodreads.com/book/isbn/<isbn>`,
     else (v1.1) resolve via title/author search (below); books with no
     title at all are recorded as skipped.
   - Fetch with Calibre's `browser()` (Mozilla user agent), 30 s timeout,
     one retry on network error.
   - Parse the average rating (see below). Record
     `(book_id, rating, discovered_goodreads_id | None)` on success, else a
     failure with reason.
   - Sleep 1 second between requests (politeness delay).
   - Check the job's abort flag every iteration so a kill stops network
     traffic promptly (see Error handling for kill semantics).
3. **GUI thread (completion callback):**
   - Bulk-write ratings: one `db.new_api.set_field('#goodreads_rating', ...)`
     call.
   - For books matched via ISBN, add the discovered `goodreads:<id>`
     identifier so future refreshes are direct lookups.
   - Refresh the library view rows; show the summary dialog.
   - No database writes happen on the worker thread.

## Goodreads page parsing

Two independent extraction strategies, tried in order:

1. **JSON-LD (primary):** every Goodreads book page embeds
   `<script type="application/ld+json">` containing a schema.org `Book` with
   `aggregateRating.ratingValue`. Parse all ld+json blocks, take the first
   with a plausible `ratingValue` (0 < value <= 5).
2. **Next.js data blob (fallback):** the page's `__NEXT_DATA__` JSON contains
   `"averageRating": <float>`; extract via targeted regex, same plausibility
   check.

ISBN lookups redirect to the canonical book page; extract the Goodreads ID
from the final URL with regex `/book/show/(\d+)`.

## Title/author search fallback (v1.1)

Books with neither a goodreads identifier nor an ISBN are resolved via
Goodreads' own search endpoint (verified live 2026-07-14):

- Endpoint: `https://www.goodreads.com/book/auto_complete?format=json&q=<query>`
  where the query is `<title> <first author>` (URL-encoded). Returns a JSON
  list of hits with `bookId`, `bookTitleBare`, `title`, and `author.name`;
  an unmatchable query returns `[]`.
- **Confidence gate** — a hit is accepted only if BOTH:
  - normalized title tokens match as a prefix in either direction
    (calibre `Wool (Wool Trilogy Series)` matches hit `Wool`; `Burn` does
    NOT match `Burning`), and
  - when the calibre book has authors, at least one author's surname token
    appears in the hit's author name. Surname = last token of the pre-comma
    segment for "Last, First"-stored authors ("Le Guin, Ursula K." →
    "guin"), else the last name token. (Books with no authors match on
    title alone.) Diacritics are not folded: "José"/"Jose" is a miss — the
    safe direction (unmatched), accepted.
  Only the first 5 hits are considered; `bookId` must be numeric.
- A confident match is treated exactly like a goodreads identifier: the book
  page is fetched for the rating (one extra request, politeness delay
  between search and page fetch) and the discovered ID is written back to
  the book's identifiers.
- **ISBN-404 fall-through (v1.2):** when an ISBN lookup returns a definitive
  HTTP 404 (the ISBN is unknown to Goodreads) and the book has a title, the
  plugin falls through to the same title/author search instead of failing.
  A 404 on a stored *goodreads identifier* does NOT fall through — a stale
  explicit ID is surfaced as a failure for the user to see.
- No confident match → the book is reported in a new **unmatched** bucket
  ("no confident Goodreads match") — never a silent wrong guess. Unmatched
  is a data condition, not a failure: it does not count toward the
  rate-limit guard, and (v1.2) it resets the consecutive-failure counter —
  the server demonstrably answered. Page-fetch failures after a successful
  search still count toward the guard, so a search-answers-but-pages-fail
  pattern trips it. A failed search *request* counts like any other fetch
  failure. An ISBN-404 that falls through to search is not itself counted;
  the outcome of the search path is what counts.

## Error handling

- **Per-book failure** (HTTP error, 404 unknown ISBN, parse failure): report
  the book as failed with a reason; never modify its existing column value.
- **Rate-limit guard:** 5 consecutive fetch failures abort the run early with
  a "Goodreads may be rate-limiting you — try again later" message. Results
  collected before the abort are still written.
- **Cancellation:** killing the job from calibre's Jobs panel discards that
  run's results — calibre never invokes the completion callback for killed
  jobs (verified against calibre source; this is standard behavior for all
  calibre jobs). The worker polls the abort flag so a kill stops network
  traffic promptly. The internal rate-limit stop is a normal completion:
  everything collected before it is written.
- **Missing column at run time:** offer to create it, then stop (fetch only
  runs when the column exists).

## Testing

- **Unit tests** (plain `python3 -m unittest` / pytest, no Calibre):
  - `parse.py` against saved fixture pages: a real book page (JSON-LD path),
    a doctored page without JSON-LD (fallback path), garbage HTML (failure
    path), plausibility rejection (e.g. ratingValue 0 or > 5).
  - URL building: goodreads ID present / ISBN only / neither; ID extraction
    from redirect URLs.
  - `worker.py` with a fake fetcher: success, per-book failure, retry,
    consecutive-failure abort, abort-flag handling, skip accounting.
- **Live smoke test:** a `calibre-debug -e` script fetching 2–3 real books
  end to end (network required; run manually, not in CI).
- **Manual GUI pass:** install with `calibre-customize -b goodreads_rating`,
  verify button, first-run column creation + restart flow, job run, summary
  counts, cancellation, ISBN-fallback identifier write-back.

## Out of scope (deliberate)

- No settings/config dialog: column lookup name (`#goodreads_rating`) and the
  1 s delay are hardcoded.
- No ratings-count column.
- ~~No title/author search fallback~~ (added in v1.1 with a confidence
  gate; see above).
- No scheduled/automatic refresh.
- No personal-rating (Goodreads account) support.

## Risks

- **Goodreads markup changes** could break parsing; mitigated by two
  independent parsers and by keeping all parsing in one small stdlib-only
  module.
- **Scraping pace:** ~1 book/second means large libraries take minutes; the
  job is background and cancellable, and this is an accepted trade-off for
  politeness.
