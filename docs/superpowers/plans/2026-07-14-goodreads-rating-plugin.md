# Goodreads Average Rating Calibre Plugin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Calibre GUI plugin that fetches Goodreads community average ratings on demand (toolbar button) into a `#goodreads_rating` float custom column.

**Architecture:** Standard Calibre ZIP plugin: an `InterfaceActionBase` wrapper (`__init__.py`) pointing at an `InterfaceAction` (`ui.py`) that launches a `ThreadedJob`. The job body (`worker.py`) loops over books, fetching Goodreads pages and extracting ratings via pure stdlib functions (`parse.py`). All DB writes happen in the completion callback on the GUI thread. `parse.py` and `worker.py` are unit-testable under plain `python3` (no Calibre).

**Tech Stack:** Python 3 (Calibre's embedded interpreter for the plugin; system `python3` + `unittest` for tests). No third-party dependencies.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-14-goodreads-rating-plugin-design.md`. Read it before starting any task.
- Repo root: `/Users/toddcooke/IdeaProjects/calibre_goodreads`. All paths/commands below are relative to it unless absolute.
- Calibre binaries (macOS): `/Applications/calibre.app/Contents/MacOS/calibre-customize` and `/Applications/calibre.app/Contents/MacOS/calibre-debug`. The user runs Calibre 9.x.
- `minimum_calibre_version = (5, 35, 0)` (needs `CreateNewCustomColumn`, added in 5.35).
- Column: lookup name `#goodreads_rating`, heading `Goodreads Rating`, datatype `float`, `display={'number_format': '{:.2f}', 'decimals': 2}`.
- Plugin import namespace: `calibre_plugins.goodreads_rating` — requires the empty marker file `goodreads_rating/plugin-import-name-goodreads_rating.txt` inside the ZIP.
- `parse.py` must import ONLY stdlib. `worker.py` may import calibre ONLY lazily (inside function bodies).
- Constants: request delay `1.0` s, `MAX_CONSECUTIVE_FAILURES = 5`, plausible rating range `0 < r <= 5`.
- Run unit tests with: `python3 -m unittest discover -s tests -v` (from repo root).
- Makefile recipes MUST be indented with tabs, not spaces.
- Commit at the end of every task. Do not push (no remote).
- The GUI steps in Tasks 5–7 launch Calibre. Calibre must NOT already be running (`pgrep -x calibre`); if it is, ask the user to quit it first.
- Verified API facts this plan relies on (do not re-derive):
  - `ThreadedJob(type_, description, func, args, kwargs, callback, max_concurrent_count=1, killable=True, log=None)`; calibre injects `abort` (threading.Event), `log` (GUILog), `notifications` (queue.Queue taking `(fraction, message)`) into `kwargs`; `func`'s return value becomes `job.result`; callback gets the job as sole argument and runs on the WORKER thread — always wrap it in `calibre.gui2.Dispatcher`. Callback is NOT called for user-killed jobs.
  - `CreateNewCustomColumn(gui).create_column(lookup_name, column_heading, datatype, is_multiple, display={})` returns `(Result, msg)`; `Result` is a class-attribute enum (`CreateNewCustomColumn.Result.COLUMN_ADDED`, `.MUST_RESTART`, `.CANCELED`, ...); calibre must restart after creation.
  - `db.new_api.set_field(name, {book_id: value})` returns the set of changed ids; `set_field('identifiers', ...)` REPLACES the whole dict — merge first. `db.new_api.field_for('identifiers', book_id)` returns `{}` when empty.
  - Column existence: `'#goodreads_rating' in gui.current_db.new_api.fields`.
  - GUI refresh: `gui.iactions['Edit Metadata'].refresh_gui(book_ids, covers_changed=False)`.
  - Goodreads: book pages embed one `<script type="application/ld+json">` block with `aggregateRating.ratingValue` (JSON number); fallback `"averageRating":<num>` appears in `__NEXT_DATA__`. ISBN URL `https://www.goodreads.com/book/isbn/<isbn>` 301-redirects to `/book/show/<digits><sep><slug>` when found, plain 404 when not.

---

### Task 1: Scaffolding + URL building in parse.py

**Files:**
- Create: `.gitignore`
- Create: `Makefile`
- Create: `goodreads_rating/parse.py`
- Create: `tests/test_parse.py`

**Interfaces:**
- Consumes: nothing (first task).
- Produces: `parse.build_url(goodreads_id, isbn) -> str | None` — Goodreads ID wins over ISBN; `None`/empty for both -> `None`. Module constants `SHOW_URL`, `ISBN_URL` (format strings).

- [ ] **Step 1: Create `.gitignore`**

```
__pycache__/
*.pyc
*.zip
```

- [ ] **Step 2: Create `Makefile`** (recipes indented with TABS)

```make
CALIBRE_CUSTOMIZE = /Applications/calibre.app/Contents/MacOS/calibre-customize
CALIBRE_DEBUG = /Applications/calibre.app/Contents/MacOS/calibre-debug

.PHONY: test install smoke

test:
	python3 -m unittest discover -s tests -v

install:
	$(CALIBRE_CUSTOMIZE) -b goodreads_rating

smoke:
	$(CALIBRE_DEBUG) -e scripts/smoke_test.py
```

- [ ] **Step 3: Write the failing tests** — create `tests/test_parse.py`:

```python
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'goodreads_rating'))

import parse  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding='utf-8') as f:
        return f.read()


class TestBuildUrl(unittest.TestCase):

    def test_prefers_goodreads_id(self):
        self.assertEqual(parse.build_url('5107', '9780316769488'),
                         'https://www.goodreads.com/book/show/5107')

    def test_falls_back_to_isbn(self):
        self.assertEqual(parse.build_url(None, '9780316769488'),
                         'https://www.goodreads.com/book/isbn/9780316769488')

    def test_none_when_no_identifiers(self):
        self.assertIsNone(parse.build_url(None, None))

    def test_empty_strings_count_as_missing(self):
        self.assertIsNone(parse.build_url('', ''))


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -v`
Expected: ERROR — `ModuleNotFoundError: No module named 'parse'`

- [ ] **Step 5: Write minimal implementation** — create `goodreads_rating/parse.py`:

```python
"""Pure parsing/URL helpers. MUST stay importable without calibre (stdlib only)."""

SHOW_URL = 'https://www.goodreads.com/book/show/{}'
ISBN_URL = 'https://www.goodreads.com/book/isbn/{}'


def build_url(goodreads_id, isbn):
    """URL for a book's Goodreads page, preferring the goodreads id. None if neither."""
    if goodreads_id:
        return SHOW_URL.format(goodreads_id)
    if isbn:
        return ISBN_URL.format(isbn)
    return None
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 4 tests passed.

- [ ] **Step 7: Commit**

```bash
git add .gitignore Makefile goodreads_rating/parse.py tests/test_parse.py
git commit -m "feat: scaffolding and Goodreads URL building"
```

---

### Task 2: Rating and book-id extraction in parse.py

**Files:**
- Create: `tests/fixtures/book_page.html`
- Create: `tests/fixtures/book_page_no_ldjson.html`
- Create: `tests/fixtures/garbage.html`
- Create (copy): `tests/fixtures/real_book_page.html`
- Modify: `goodreads_rating/parse.py`
- Modify: `tests/test_parse.py`

**Interfaces:**
- Consumes: `parse.py` from Task 1.
- Produces: `parse.extract_rating(html) -> float | None` (JSON-LD `aggregateRating.ratingValue` first, `"averageRating"` regex fallback; only `0 < r <= 5` accepted) and `parse.extract_book_id(url) -> str | None` (digits from `/book/show/<digits>...`).

- [ ] **Step 1: Create fixtures.** `tests/fixtures/book_page.html` — the JSON-LD block is VERBATIM from a live Goodreads page (fetched 2026-07-14); keep it on one line:

```html
<!DOCTYPE html>
<html>
<head>
<title>The Catcher in the Rye by J.D. Salinger | Goodreads</title>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Book","name":"The Catcher in the Rye","image":"https://m.media-amazon.com/images/S/compressed.photo.goodreads.com/books/1398034300i/5107.jpg","bookFormat":"Paperback","numberOfPages":277,"inLanguage":"English","isbn":"9780316769174","awards":"Teen Read Award Best All-Time-Fave (2010), National Book Award Finalist Fiction (1952)","author":[{"@type":"Person","name":"J.D. Salinger","url":"https://www.goodreads.com/author/show/819789.J_D_Salinger"}],"aggregateRating":{"@type":"AggregateRating","ratingValue":3.8,"ratingCount":3979322,"reviewCount":107623}}</script>
</head>
<body><h1>The Catcher in the Rye</h1></body>
</html>
```

`tests/fixtures/book_page_no_ldjson.html` (fallback path — shape mimics `__NEXT_DATA__`):

```html
<!DOCTYPE html>
<html>
<head><title>Some Book | Goodreads</title></head>
<body>
<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"apolloState":{"Book:kca://book/amzn1.gr.book.v1.abc":{"stats":{"__typename":"BookOrWorkStats","averageRating":3.8,"ratingsCount":3979322,"textReviewsCount":107623}}}}}}</script>
</body>
</html>
```

`tests/fixtures/garbage.html` (the word averageRating in prose must NOT match):

```html
<!DOCTYPE html>
<html><head><title>Not a book page</title></head>
<body><p>Nothing here. Maybe 4.5 stars? averageRating is mentioned in prose only.</p></body></html>
```

- [ ] **Step 2: Copy the real captured page** (824 KB, fetched live during research) as a robustness fixture:

```bash
cp "/private/tmp/claude-501/-Users-toddcooke-IdeaProjects-calibre-goodreads/20e9ee30-a467-4633-b306-375993c25781/scratchpad/gr_book.html" tests/fixtures/real_book_page.html
```

If that file no longer exists, re-fetch it:

```bash
curl -sL -A 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36' \
  https://www.goodreads.com/book/show/5107 -o tests/fixtures/real_book_page.html
```

NOTE: if re-fetched, the live rating may have drifted from 3.8 — if the `test_real_full_page` test below fails on the exact value, update that one assertion to the currently printed value (and only that assertion).

- [ ] **Step 3: Write the failing tests** — append to `tests/test_parse.py`:

```python
LDJSON_TEMPLATE = ('<html><script type="application/ld+json">'
                   '{"@type":"Book","aggregateRating":{"@type":"AggregateRating","ratingValue":%s}}'
                   '</script></html>')


class TestExtractRating(unittest.TestCase):

    def test_jsonld_page(self):
        self.assertEqual(parse.extract_rating(fixture('book_page.html')), 3.8)

    def test_fallback_next_data(self):
        self.assertEqual(parse.extract_rating(fixture('book_page_no_ldjson.html')), 3.8)

    def test_garbage_returns_none(self):
        self.assertIsNone(parse.extract_rating(fixture('garbage.html')))

    def test_zero_rating_rejected(self):
        self.assertIsNone(parse.extract_rating(LDJSON_TEMPLATE % '0'))

    def test_rating_above_five_rejected(self):
        self.assertIsNone(parse.extract_rating(LDJSON_TEMPLATE % '9.9'))

    def test_string_rating_value_accepted(self):
        self.assertEqual(parse.extract_rating(LDJSON_TEMPLATE % '"4.1"'), 4.1)

    def test_malformed_jsonld_falls_back(self):
        html = ('<html><script type="application/ld+json">{not json'
                '</script><script>{"averageRating":4.4}</script></html>')
        self.assertEqual(parse.extract_rating(html), 4.4)

    @unittest.skipUnless(os.path.exists(os.path.join(FIXTURES, 'real_book_page.html')),
                         'real page fixture not present')
    def test_real_full_page(self):
        self.assertEqual(parse.extract_rating(fixture('real_book_page.html')), 3.8)


class TestExtractBookId(unittest.TestCase):

    def test_dot_slug(self):
        self.assertEqual(parse.extract_book_id(
            'https://www.goodreads.com/book/show/7178.The_Catcher_in_the_Rye'), '7178')

    def test_hyphen_slug(self):
        self.assertEqual(parse.extract_book_id(
            'https://www.goodreads.com/book/show/17830588-the-mortal-religion'), '17830588')

    def test_bare_id(self):
        self.assertEqual(parse.extract_book_id('https://www.goodreads.com/book/show/5107'), '5107')

    def test_non_book_url(self):
        self.assertIsNone(parse.extract_book_id('https://www.goodreads.com/book/isbn/12345'))

    def test_none_url(self):
        self.assertIsNone(parse.extract_book_id(None))
```

- [ ] **Step 4: Run tests to verify the new ones fail**

Run: `python3 -m unittest discover -s tests -v`
Expected: FAIL/ERROR — `AttributeError: module 'parse' has no attribute 'extract_rating'` (and `extract_book_id`); the 4 Task 1 tests still pass.

- [ ] **Step 5: Implement** — append to `goodreads_rating/parse.py`:

```python
import json
import re

LDJSON_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL)
AVERAGE_RATING_RE = re.compile(r'"averageRating"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
BOOK_ID_RE = re.compile(r'/book/show/(\d+)')


def _plausible(value):
    """float(value) if it is a sane Goodreads average (0 < r <= 5), else None."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if 0 < v <= 5 else None


def extract_rating(html):
    """Average rating from a Goodreads book page, or None.

    Primary: schema.org JSON-LD aggregateRating.ratingValue.
    Fallback: "averageRating": <num> in the page's __NEXT_DATA__ JSON.
    """
    for block in LDJSON_RE.findall(html):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            agg = item.get('aggregateRating')
            if isinstance(agg, dict):
                v = _plausible(agg.get('ratingValue'))
                if v is not None:
                    return v
    m = AVERAGE_RATING_RE.search(html)
    if m:
        return _plausible(m.group(1))
    return None


def extract_book_id(url):
    """Numeric Goodreads book id from a /book/show/ URL, or None."""
    if not url:
        return None
    m = BOOK_ID_RE.search(url)
    return m.group(1) if m else None
```

Move the `import json` / `import re` lines to the top of the file with the module docstring (stdlib imports belong at the top; the docstring stays first).

- [ ] **Step 6: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 17 tests passed (4 + 13; `test_real_full_page` may show as skipped only if the fixture copy failed — investigate if so).

- [ ] **Step 7: Commit**

```bash
git add goodreads_rating/parse.py tests/test_parse.py tests/fixtures/
git commit -m "feat: extract Goodreads rating and book id from pages"
```

---

### Task 3: Worker core loop

**Files:**
- Create: `goodreads_rating/worker.py`
- Create: `tests/test_worker.py`

**Interfaces:**
- Consumes: `parse.build_url`, `parse.extract_rating`, `parse.extract_book_id` (Task 1–2 signatures).
- Produces:
  - `worker.fetch_ratings(books, fetch, delay=REQUEST_DELAY, sleep=time.sleep, abort=None, log=None, notifications=None) -> dict`
  - `books`: list of dicts `{'book_id': int, 'title': str, 'goodreads_id': str|None, 'isbn': str|None}`.
  - `fetch`: callable `fetch(url) -> (final_url: str, html: str)`, raises on HTTP/network error.
  - Return dict: `{'ratings': {book_id: float}, 'new_identifiers': {book_id: str}, 'skipped': [(book_id, title)], 'failed': [(book_id, title, reason)], 'not_attempted': [(book_id, title)], 'stopped_reason': None|'aborted'|'rate_limited'}`. `new_identifiers` only for books matched via ISBN.
  - Constants `worker.REQUEST_DELAY = 1.0`, `worker.MAX_CONSECUTIVE_FAILURES = 5`.
  - (Task 4 adds `fetch_ratings_job` and `default_fetcher` to this module; failure/retry/abort behavior is Task 4's scope.)

- [ ] **Step 1: Write the failing tests** — create `tests/test_worker.py`:

```python
import os
import queue
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'goodreads_rating'))

import worker  # noqa: E402

LDJSON_PAGE = ('<html><script type="application/ld+json">'
               '{"@type":"Book","aggregateRating":{"@type":"AggregateRating","ratingValue":%s}}'
               '</script></html>')

SHOW = 'https://www.goodreads.com/book/show/'
ISBN = 'https://www.goodreads.com/book/isbn/'


def book(book_id, title, goodreads_id=None, isbn=None):
    return {'book_id': book_id, 'title': title, 'goodreads_id': goodreads_id, 'isbn': isbn}


class FakeHTTP404(Exception):
    code = 404


class FakeFetch:
    """Maps url -> (final_url, html), an Exception to raise, or a list of those (consumed per call)."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        r = self.responses[url]
        if isinstance(r, list):
            r = r.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class WorkerTestBase(unittest.TestCase):

    def run_fetch(self, books, responses, **kwargs):
        fetch = FakeFetch(responses)
        sleeps = []
        result = worker.fetch_ratings(books, fetch, sleep=sleeps.append, **kwargs)
        return result, fetch, sleeps


class TestFetchRatingsCore(WorkerTestBase):

    def test_success_via_goodreads_id(self):
        books = [book(1, 'Catcher', goodreads_id='5107')]
        result, fetch, sleeps = self.run_fetch(
            books, {SHOW + '5107': (SHOW + '5107', LDJSON_PAGE % '4.2')})
        self.assertEqual(result['ratings'], {1: 4.2})
        self.assertEqual(result['new_identifiers'], {})
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['skipped'], [])
        self.assertEqual(result['not_attempted'], [])
        self.assertIsNone(result['stopped_reason'])
        self.assertEqual(sleeps, [])  # single book: no politeness delay needed

    def test_isbn_fallback_discovers_goodreads_id(self):
        books = [book(1, 'Catcher', isbn='9780316769488')]
        final = SHOW + '7178.The_Catcher_in_the_Rye'
        result, fetch, sleeps = self.run_fetch(
            books, {ISBN + '9780316769488': (final, LDJSON_PAGE % '3.8')})
        self.assertEqual(result['ratings'], {1: 3.8})
        self.assertEqual(result['new_identifiers'], {1: '7178'})

    def test_book_without_identifiers_is_skipped(self):
        books = [book(1, 'Mystery')]
        result, fetch, sleeps = self.run_fetch(books, {})
        self.assertEqual(result['skipped'], [(1, 'Mystery')])
        self.assertEqual(result['ratings'], {})
        self.assertEqual(fetch.calls, [])
        self.assertEqual(sleeps, [])  # no request made -> no delay

    def test_delay_between_requests(self):
        books = [book(1, 'A', goodreads_id='1'), book(2, 'B', goodreads_id='2')]
        result, fetch, sleeps = self.run_fetch(books, {
            SHOW + '1': (SHOW + '1', LDJSON_PAGE % '4.0'),
            SHOW + '2': (SHOW + '2', LDJSON_PAGE % '3.0'),
        })
        self.assertEqual(result['ratings'], {1: 4.0, 2: 3.0})
        self.assertEqual(sleeps, [worker.REQUEST_DELAY])

    def test_notifications_report_progress(self):
        books = [book(1, 'A', goodreads_id='1'), book(2, 'B', goodreads_id='2')]
        notifications = queue.Queue()
        self.run_fetch(books, {
            SHOW + '1': (SHOW + '1', LDJSON_PAGE % '4.0'),
            SHOW + '2': (SHOW + '2', LDJSON_PAGE % '3.0'),
        }, notifications=notifications)
        self.assertEqual(notifications.get_nowait(), (0.0, 'Fetching 1 of 2: A'))
        self.assertEqual(notifications.get_nowait(), (0.5, 'Fetching 2 of 2: B'))


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m unittest discover -s tests -v`
Expected: ERROR — `ModuleNotFoundError: No module named 'worker'`; all `test_parse` tests still pass.

- [ ] **Step 3: Implement** — create `goodreads_rating/worker.py`:

```python
"""Fetch loop for Goodreads ratings.

Importable without calibre: calibre imports happen lazily inside functions,
and the parse import falls back to a plain path import for tests.
"""

import time

try:
    from calibre_plugins.goodreads_rating.parse import build_url, extract_book_id, extract_rating
except ImportError:
    from parse import build_url, extract_book_id, extract_rating

REQUEST_DELAY = 1.0
MAX_CONSECUTIVE_FAILURES = 5


def fetch_ratings(books, fetch, delay=REQUEST_DELAY, sleep=time.sleep,
                  abort=None, log=None, notifications=None):
    """Fetch Goodreads average ratings for a list of book dicts.

    books: [{'book_id': int, 'title': str, 'goodreads_id': str|None, 'isbn': str|None}]
    fetch: callable(url) -> (final_url, html); raises on network/HTTP errors.
    """
    result = {
        'ratings': {},
        'new_identifiers': {},
        'skipped': [],
        'failed': [],
        'not_attempted': [],
        'stopped_reason': None,
    }
    consecutive_failures = 0
    total = len(books)

    for i, b in enumerate(books):
        if abort is not None and abort.is_set():
            result['stopped_reason'] = 'aborted'
            result['not_attempted'].extend((x['book_id'], x['title']) for x in books[i:])
            return result
        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            result['stopped_reason'] = 'rate_limited'
            result['not_attempted'].extend((x['book_id'], x['title']) for x in books[i:])
            return result

        book_id, title = b['book_id'], b['title']
        url = build_url(b.get('goodreads_id'), b.get('isbn'))
        if url is None:
            result['skipped'].append((book_id, title))
            continue

        if notifications is not None:
            notifications.put((i / total, 'Fetching %d of %d: %s' % (i + 1, total, title)))

        final_url, html, error = _fetch_with_retry(fetch, url, sleep, delay)
        if error is not None:
            consecutive_failures += 1
            result['failed'].append((book_id, title, error))
            if log is not None:
                log.error('%s: %s' % (title, error))
        else:
            rating = extract_rating(html)
            if rating is None:
                consecutive_failures += 1
                result['failed'].append((book_id, title, 'could not find a rating on the page'))
                if log is not None:
                    log.error('%s: could not find a rating on the page' % title)
            else:
                consecutive_failures = 0
                result['ratings'][book_id] = rating
                if not b.get('goodreads_id'):
                    discovered = extract_book_id(final_url)
                    if discovered:
                        result['new_identifiers'][book_id] = discovered
                if log is not None:
                    log.info('%s: %.2f' % (title, rating))

        if i + 1 < total:
            sleep(delay)

    return result


def _fetch_with_retry(fetch, url, sleep, delay):
    """(final_url, html, None) on success, (None, None, reason) on failure.

    One retry on any error except HTTP 404 (deterministic: the book is not there).
    """
    try:
        final_url, html = fetch(url)
        return final_url, html, None
    except Exception as e:
        if getattr(e, 'code', None) == 404:
            return None, None, 'not found on Goodreads (HTTP 404)'
        sleep(delay)
        try:
            final_url, html = fetch(url)
            return final_url, html, None
        except Exception as e2:
            return None, None, 'fetch failed: %s' % e2
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 22 tests passed (17 parse + 5 worker).

- [ ] **Step 5: Commit**

```bash
git add goodreads_rating/worker.py tests/test_worker.py
git commit -m "feat: worker fetch loop with skip, ISBN discovery, delay, progress"
```

---

### Task 4: Worker failure handling + ThreadedJob glue

**Files:**
- Modify: `goodreads_rating/worker.py`
- Modify: `tests/test_worker.py`

**Interfaces:**
- Consumes: `worker.fetch_ratings` and test helpers (`FakeFetch`, `FakeHTTP404`, `book()`, `WorkerTestBase`, `LDJSON_PAGE`, `SHOW`, `ISBN`) from Task 3 — same file, same signatures.
- Produces:
  - `worker.fetch_ratings_job(books, abort=None, log=None, notifications=None) -> dict` — the ThreadedJob entry point (kwargs injected by calibre); returns `fetch_ratings`'s dict.
  - `worker.default_fetcher() -> callable` — lazily builds a `calibre.browser()`-based `fetch(url) -> (final_url, html)` with 30 s timeout.
  - Failure semantics of `fetch_ratings` (retry once except 404; 5 consecutive failures -> `stopped_reason='rate_limited'`; abort event -> `stopped_reason='aborted'`).

Note: retry/404/parse-failure/rate-limit/abort behavior was already IMPLEMENTED in Task 3's code (`_fetch_with_retry`, the counters). This task pins it down with tests, then adds the calibre-facing glue.

- [ ] **Step 1: Write the failing/pinning tests** — append to `tests/test_worker.py`:

```python
class TestFetchRatingsFailures(WorkerTestBase):

    def test_network_error_retries_once_then_succeeds(self):
        books = [book(1, 'A', goodreads_id='1')]
        result, fetch, sleeps = self.run_fetch(
            books, {SHOW + '1': [OSError('boom'), (SHOW + '1', LDJSON_PAGE % '4.0')]})
        self.assertEqual(result['ratings'], {1: 4.0})
        self.assertEqual(result['failed'], [])
        self.assertEqual(len(fetch.calls), 2)
        self.assertEqual(sleeps, [worker.REQUEST_DELAY])  # the retry backoff

    def test_persistent_network_error_fails_book(self):
        books = [book(1, 'A', goodreads_id='1')]
        result, fetch, sleeps = self.run_fetch(
            books, {SHOW + '1': [OSError('boom'), OSError('boom again')]})
        self.assertEqual(result['ratings'], {})
        self.assertEqual(len(result['failed']), 1)
        _, _, reason = result['failed'][0]
        self.assertIn('boom again', reason)
        self.assertEqual(len(fetch.calls), 2)

    def test_http_404_does_not_retry(self):
        books = [book(1, 'A', isbn='0000000000')]
        result, fetch, sleeps = self.run_fetch(books, {ISBN + '0000000000': FakeHTTP404()})
        self.assertEqual(result['failed'], [(1, 'A', 'not found on Goodreads (HTTP 404)')])
        self.assertEqual(len(fetch.calls), 1)

    def test_unparseable_page_fails_book(self):
        books = [book(1, 'A', goodreads_id='1')]
        result, fetch, sleeps = self.run_fetch(
            books, {SHOW + '1': (SHOW + '1', '<html>no rating here</html>')})
        self.assertEqual(result['failed'],
                         [(1, 'A', 'could not find a rating on the page')])

    def test_stops_after_consecutive_failures(self):
        books = [book(i, 'B%d' % i, goodreads_id=str(i)) for i in range(1, 8)]
        responses = {SHOW + str(i): [OSError('x'), OSError('x')] for i in range(1, 8)}
        result, fetch, sleeps = self.run_fetch(books, responses)
        self.assertEqual(len(result['failed']), worker.MAX_CONSECUTIVE_FAILURES)
        self.assertEqual(result['stopped_reason'], 'rate_limited')
        self.assertEqual(result['not_attempted'], [(6, 'B6'), (7, 'B7')])

    def test_success_resets_failure_counter(self):
        books = ([book(i, 'F%d' % i, goodreads_id=str(i)) for i in range(1, 5)] +
                 [book(5, 'OK', goodreads_id='5')] +
                 [book(i, 'G%d' % i, goodreads_id=str(i)) for i in range(6, 10)])
        responses = {SHOW + str(i): [OSError('x'), OSError('x')] for i in range(1, 5)}
        responses[SHOW + '5'] = (SHOW + '5', LDJSON_PAGE % '4.0')
        responses.update({SHOW + str(i): [OSError('x'), OSError('x')] for i in range(6, 10)})
        result, fetch, sleeps = self.run_fetch(books, responses)
        self.assertIsNone(result['stopped_reason'])  # 4 fails, success, 4 fails: never 5 in a row
        self.assertEqual(result['ratings'], {5: 4.0})
        self.assertEqual(len(result['failed']), 8)

    def test_abort_stops_promptly(self):
        abort = threading.Event()
        books = [book(1, 'A', goodreads_id='1'), book(2, 'B', goodreads_id='2')]

        def fetch(url):
            abort.set()  # simulate the user killing the job mid-run
            return SHOW + '1', LDJSON_PAGE % '4.0'

        result = worker.fetch_ratings(books, fetch, sleep=lambda s: None, abort=abort)
        self.assertEqual(result['ratings'], {1: 4.0})
        self.assertEqual(result['stopped_reason'], 'aborted')
        self.assertEqual(result['not_attempted'], [(2, 'B')])


class TestJobGlue(unittest.TestCase):

    def test_module_imports_without_calibre(self):
        # worker was imported at module load without calibre on the path;
        # the calibre-facing helpers must exist and stay lazy.
        self.assertTrue(callable(worker.fetch_ratings_job))
        self.assertTrue(callable(worker.default_fetcher))
```

- [ ] **Step 2: Run tests — failure tests should PASS (behavior exists from Task 3); glue test FAILS**

Run: `python3 -m unittest discover -s tests -v`
Expected: `TestJobGlue.test_module_imports_without_calibre` ERRORs with `AttributeError: module 'worker' has no attribute 'fetch_ratings_job'`. The 7 failure tests pass — if any of them fails instead, fix `fetch_ratings` (do NOT weaken the test).

- [ ] **Step 3: Implement the glue** — append to `goodreads_rating/worker.py`:

```python
def default_fetcher():
    """fetch(url) -> (final_url, html) using calibre's mechanize browser. Lazy calibre import."""
    from calibre import browser
    br = browser()

    def fetch(url):
        res = br.open_novisit(url, timeout=30)
        raw = res.read()
        return res.geturl(), raw.decode('utf-8', 'replace')

    return fetch


def fetch_ratings_job(books, abort=None, log=None, notifications=None):
    """Entry point run by calibre's ThreadedJob (abort/log/notifications injected)."""
    return fetch_ratings(books, default_fetcher(), abort=abort, log=log,
                         notifications=notifications)
```

- [ ] **Step 4: Run tests to verify everything passes**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 30 tests passed.

- [ ] **Step 5: Commit**

```bash
git add goodreads_rating/worker.py tests/test_worker.py
git commit -m "feat: worker failure handling pinned by tests; add ThreadedJob glue"
```

---

### Task 5: Plugin wrapper + installability

**Files:**
- Create: `goodreads_rating/__init__.py`
- Create: `goodreads_rating/plugin-import-name-goodreads_rating.txt` (empty)
- Create: `goodreads_rating/ui.py` (minimal stub — replaced wholesale in Task 6)

**Interfaces:**
- Consumes: nothing from earlier tasks at runtime (stub does not import worker yet).
- Produces: an installable plugin named `Goodreads Average Rating`; module namespace `calibre_plugins.goodreads_rating`; `ui.GoodreadsRatingAction` (InterfaceAction, `name = 'Goodreads Average Rating'`) that Task 6 fills in.

- [ ] **Step 1: Create the marker file** (this is what makes `calibre_plugins.goodreads_rating` importable — verified against calibre's zipplugin loader):

```bash
touch goodreads_rating/plugin-import-name-goodreads_rating.txt
```

- [ ] **Step 2: Create `goodreads_rating/__init__.py`:**

```python
from calibre.customize import InterfaceActionBase


class GoodreadsRatingPlugin(InterfaceActionBase):

    name = 'Goodreads Average Rating'
    description = 'Fetch the Goodreads community average rating into the #goodreads_rating column'
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'Todd Cooke'
    version = (1, 0, 0)
    minimum_calibre_version = (5, 35, 0)
    actual_plugin = 'calibre_plugins.goodreads_rating.ui:GoodreadsRatingAction'

    def is_customizable(self):
        return False
```

- [ ] **Step 3: Create the stub `goodreads_rating/ui.py`:**

```python
from calibre.gui2 import info_dialog
from calibre.gui2.actions import InterfaceAction


class GoodreadsRatingAction(InterfaceAction):

    name = 'Goodreads Average Rating'
    action_spec = ('Goodreads Rating', 'rating.png',
                   'Fetch Goodreads average ratings', None)

    def genesis(self):
        self.qaction.triggered.connect(self.show_hello)

    def show_hello(self):
        info_dialog(self.gui, 'Goodreads Rating', 'Plugin loaded OK.', show=True)
```

- [ ] **Step 4: Install and verify registration**

Run:
```bash
/Applications/calibre.app/Contents/MacOS/calibre-customize -b goodreads_rating
/Applications/calibre.app/Contents/MacOS/calibre-customize -l | grep -A1 "Goodreads Average Rating"
```
Expected: first command prints `Plugin updated: Goodreads Average Rating (1, 0, 0)` (or `added`); second shows the plugin in the list. Then verify the wrapper resolves:
```bash
/Applications/calibre.app/Contents/MacOS/calibre-debug -c "from calibre.customize.ui import find_plugin; p = find_plugin('Goodreads Average Rating'); print(p.name, p.version, p.actual_plugin)"
```
Expected: `Goodreads Average Rating (1, 0, 0) calibre_plugins.goodreads_rating.ui:GoodreadsRatingAction`

- [ ] **Step 5: GUI startup smoke check.** Precondition: calibre must not be running (`pgrep -x calibre` empty; if not, ask the user to quit calibre). Then:

```bash
LOG="/private/tmp/claude-501/-Users-toddcooke-IdeaProjects-calibre-goodreads/20e9ee30-a467-4633-b306-375993c25781/scratchpad/calibre_gui_task5.log"
/Applications/calibre.app/Contents/MacOS/calibre-debug -g > "$LOG" 2>&1 &
CPID=$!
sleep 25
kill $CPID 2>/dev/null
sleep 2
grep -i -B2 -A8 "traceback" "$LOG" || echo "NO TRACEBACKS - plugin loaded cleanly"
```
Expected: `NO TRACEBACKS - plugin loaded cleanly`. If a traceback mentions `goodreads_rating`, fix before proceeding. (The toolbar button may need adding via Preferences → Toolbars & menus → The main toolbar if calibre didn't place it automatically — full visual check happens in Task 7.)

- [ ] **Step 6: Commit**

```bash
git add goodreads_rating/__init__.py goodreads_rating/plugin-import-name-goodreads_rating.txt goodreads_rating/ui.py
git commit -m "feat: installable plugin wrapper with stub action"
```

---

### Task 6: Full UI action

**Files:**
- Modify: `goodreads_rating/ui.py` (replace the stub wholesale with the code below)

**Interfaces:**
- Consumes: `worker.fetch_ratings_job(books, ...)` and `worker.MAX_CONSECUTIVE_FAILURES` (Task 4); books list shape from Task 3; the job-result dict shape from Task 3.
- Produces: the finished user-facing behavior. No later task imports from `ui.py`.

- [ ] **Step 1: Replace `goodreads_rating/ui.py` entirely with:**

```python
from qt.core import QMenu

from calibre.gui2 import Dispatcher, error_dialog, info_dialog, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.threaded_jobs import ThreadedJob

from calibre_plugins.goodreads_rating.worker import (
    MAX_CONSECUTIVE_FAILURES, fetch_ratings_job,
)

COLUMN = '#goodreads_rating'


class GoodreadsRatingAction(InterfaceAction):

    name = 'Goodreads Average Rating'
    action_spec = ('Goodreads Rating', 'rating.png',
                   'Fetch Goodreads average ratings into the %s column' % COLUMN, None)

    def genesis(self):
        self.menu = QMenu(self.gui)
        self.create_menu_action(
            self.menu, 'goodreads-rating-update-selected', 'Update selected books',
            icon='rating.png', triggered=self.update_selected)
        self.create_menu_action(
            self.menu, 'goodreads-rating-update-all', 'Update all books',
            icon='rating.png', triggered=self.update_all)
        self.qaction.setMenu(self.menu)
        self.qaction.triggered.connect(self.update_selected)

    # ---- entry points ----------------------------------------------------

    def update_selected(self):
        book_ids = self.gui.library_view.get_selected_ids()
        if not book_ids:
            info_dialog(self.gui, 'No books selected',
                        'Select one or more books first, or use "Update all books" '
                        'from this button\'s menu.', show=True)
            return
        self.start_update(book_ids)

    def update_all(self):
        db = self.gui.current_db.new_api
        self.start_update(sorted(db.all_book_ids()))

    # ---- column ----------------------------------------------------------

    def ensure_column(self):
        """True if the rating column exists. Otherwise offer to create it and return False
        (creation requires a calibre restart, so fetching never proceeds in that session)."""
        db = self.gui.current_db.new_api
        if COLUMN in db.fields:
            return True
        if not question_dialog(
                self.gui, 'Create Goodreads rating column?',
                'The column %s does not exist yet. Create it now? '
                'Calibre must be restarted afterwards, then run the update again.' % COLUMN):
            return False
        from calibre.gui2.preferences.create_custom_column import CreateNewCustomColumn
        creator = CreateNewCustomColumn(self.gui)
        result, msg = creator.create_column(
            COLUMN, 'Goodreads Rating', 'float', False,
            display={'number_format': '{:.2f}', 'decimals': 2})
        if result == CreateNewCustomColumn.Result.COLUMN_ADDED:
            info_dialog(self.gui, 'Column created',
                        'The %s column was created. Restart calibre, then run '
                        'the update again.' % COLUMN, show=True)
        elif result == CreateNewCustomColumn.Result.MUST_RESTART:
            info_dialog(self.gui, 'Restart required',
                        'Calibre is already waiting for a restart. Restart calibre, '
                        'then try again.', show=True)
        elif result != CreateNewCustomColumn.Result.CANCELED:
            error_dialog(self.gui, 'Could not create column', str(msg), show=True)
        return False

    # ---- job -------------------------------------------------------------

    def start_update(self, book_ids):
        if not self.ensure_column():
            return
        db = self.gui.current_db.new_api
        books = []
        for book_id in book_ids:
            identifiers = db.field_for('identifiers', book_id) or {}
            books.append({
                'book_id': book_id,
                'title': db.field_for('title', book_id) or 'Unknown',
                'goodreads_id': identifiers.get('goodreads'),
                'isbn': identifiers.get('isbn'),
            })
        job = ThreadedJob(
            'goodreads_rating',
            'Fetching Goodreads ratings for %d book(s)' % len(books),
            fetch_ratings_job, (books,), {},
            Dispatcher(self.job_done))
        self.gui.job_manager.run_threaded_job(job)
        self.gui.status_bar.show_message(
            'Fetching Goodreads ratings for %d book(s)' % len(books), 3000)

    def job_done(self, job):
        if job.failed:
            self.gui.job_exception(job, dialog_title='Failed to fetch Goodreads ratings')
            return
        result = job.result
        db = self.gui.current_db.new_api

        changed = set()
        if result['ratings']:
            changed |= db.set_field(COLUMN, result['ratings'])
        if result['new_identifiers']:
            merged = {}
            for book_id, gr_id in result['new_identifiers'].items():
                identifiers = dict(db.field_for('identifiers', book_id) or {})
                identifiers['goodreads'] = gr_id
                merged[book_id] = identifiers
            changed |= db.set_field('identifiers', merged)
        if changed:
            self.gui.iactions['Edit Metadata'].refresh_gui(list(changed), covers_changed=False)

        self.show_summary(result)

    # ---- reporting ---------------------------------------------------------

    def show_summary(self, result):
        parts = ['Updated %d book(s).' % len(result['ratings'])]
        if result['skipped']:
            parts.append('Skipped %d (no Goodreads ID or ISBN).' % len(result['skipped']))
        if result['failed']:
            parts.append('Failed %d.' % len(result['failed']))
        if result['not_attempted']:
            parts.append('Not attempted %d.' % len(result['not_attempted']))
        if result['stopped_reason'] == 'rate_limited':
            parts.append('Stopped early after %d consecutive failures - Goodreads may '
                         'be rate-limiting you. Try again later.' % MAX_CONSECUTIVE_FAILURES)

        details = []
        details.extend('Skipped: %s' % title for _id, title in result['skipped'])
        details.extend('Failed: %s - %s' % (title, reason)
                       for _id, title, reason in result['failed'])
        details.extend('Not attempted: %s' % title for _id, title in result['not_attempted'])

        info_dialog(self.gui, 'Goodreads ratings',
                    '\n'.join(parts), det_msg='\n'.join(details), show=True)
```

- [ ] **Step 2: Confirm unit tests still pass** (ui.py is not unit-tested, but nothing else may regress)

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 30 tests.

- [ ] **Step 3: Reinstall and repeat the startup smoke check** (calibre not running first — `pgrep -x calibre`):

```bash
/Applications/calibre.app/Contents/MacOS/calibre-customize -b goodreads_rating
LOG="/private/tmp/claude-501/-Users-toddcooke-IdeaProjects-calibre-goodreads/20e9ee30-a467-4633-b306-375993c25781/scratchpad/calibre_gui_task6.log"
/Applications/calibre.app/Contents/MacOS/calibre-debug -g > "$LOG" 2>&1 &
CPID=$!
sleep 25
kill $CPID 2>/dev/null
sleep 2
grep -i -B2 -A8 "traceback" "$LOG" || echo "NO TRACEBACKS - plugin loaded cleanly"
```
Expected: `NO TRACEBACKS - plugin loaded cleanly`. An import error in ui.py (bad worker import, missing qt name) WILL show here — fix before committing.

- [ ] **Step 4: Commit**

```bash
git add goodreads_rating/ui.py
git commit -m "feat: full UI action - column creation, job launch, summary dialog"
```

---

### Task 7: Live smoke test, README, final verification

**Files:**
- Create: `scripts/smoke_test.py`
- Create: `README.md`

**Interfaces:**
- Consumes: `worker.fetch_ratings`, `worker.default_fetcher` (Task 3/4 signatures); `make install` / `make smoke` targets from Task 1.
- Produces: repeatable end-to-end verification; user-facing docs.

- [ ] **Step 1: Create `scripts/smoke_test.py`** (live network; run via `calibre-debug -e`):

```python
"""Live smoke test: fetches real Goodreads pages. Run with:
    /Applications/calibre.app/Contents/MacOS/calibre-debug -e scripts/smoke_test.py
Requires network. Run `make install` first so calibre_plugins imports resolve
to the same code as the working tree.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'goodreads_rating'))

from worker import default_fetcher, fetch_ratings  # noqa: E402

books = [
    {'book_id': 1, 'title': 'Catcher via goodreads id', 'goodreads_id': '5107', 'isbn': None},
    {'book_id': 2, 'title': 'Catcher via ISBN', 'goodreads_id': None, 'isbn': '9780316769488'},
    {'book_id': 3, 'title': 'No identifiers', 'goodreads_id': None, 'isbn': None},
]

result = fetch_ratings(books, default_fetcher())
print(result)

assert 1 in result['ratings'] and 0 < result['ratings'][1] <= 5, 'book 1: no plausible rating'
assert 2 in result['ratings'] and 0 < result['ratings'][2] <= 5, 'book 2: no plausible rating'
assert result['new_identifiers'].get(2), 'book 2: expected a discovered goodreads id'
assert result['skipped'] == [(3, 'No identifiers')], 'book 3: expected skipped'
assert result['failed'] == [], 'expected no failures'
print('SMOKE TEST PASSED')
```

- [ ] **Step 2: Run it**

Run: `make install && make smoke`
Expected: the printed result dict, then `SMOKE TEST PASSED`. (Network hiccups: retry once; if Goodreads blocks, report and continue — the unit suite is the gate, this is a live sanity check.)

- [ ] **Step 3: Create `README.md`:**

```markdown
# Goodreads Average Rating — calibre plugin

Fetches the Goodreads community average rating (e.g. 4.23) for books in your
calibre library into a `#goodreads_rating` numeric column, on demand.

## Install

    make install    # runs: calibre-customize -b goodreads_rating

Then restart calibre. A "Goodreads Rating" star button appears in the toolbar
(if not, add it under Preferences → Toolbars & menus → The main toolbar).

## Use

1. Select books (or use the button's menu → "Update all books").
2. Click the button. On first run it offers to create the `#goodreads_rating`
   column — accept, restart calibre, run again.
3. The fetch runs as a background job (bottom-right spinner). When it
   finishes you get a summary: updated / skipped / failed.

Books are matched by their `goodreads` identifier, falling back to ISBN
(a successful ISBN match saves the goodreads id back to the book). Books with
neither are skipped. Requests are throttled to ~1/second, so large selections
take a while; the job is cancellable (cancelling discards that run's results).

## Development

    make test     # unit tests (plain python3, no calibre needed)
    make smoke    # live end-to-end check against goodreads.com (needs network)

Design docs: `docs/superpowers/specs/`, plan: `docs/superpowers/plans/`.
```

- [ ] **Step 4: Full unit suite one last time**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 30 tests.

- [ ] **Step 5: Manual GUI acceptance pass (with the user).** Launch `open -a calibre` (their normal instance) and walk through, confirming each:
  1. Toolbar shows the star "Goodreads Rating" button (add via Preferences → Toolbars & menus if absent).
  2. Click with no selection → "No books selected" info dialog.
  3. Click with books selected and no column → creation offer → accept → "restart calibre" info. Restart calibre. Preferences → Add your own columns shows `#goodreads_rating` (Goodreads Rating, float).
  4. Select 3–5 books (mix: with goodreads id, with only ISBN, with neither) → Update selected → Jobs spinner runs → summary counts match expectations → column shows 2-decimal values → an ISBN-only book now has a `goodreads` identifier (Edit metadata → Ids).
  5. "Update all books" on a larger set → kill the job from the Jobs panel mid-run → job stops within ~a second of the next iteration; no partial write, no summary dialog (expected kill semantics), no error popup.
- [ ] **Step 6: Commit**

```bash
git add scripts/smoke_test.py README.md
git commit -m "feat: live smoke test and README"
```
