# Goodreads Search Fallback (v1.1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Books with neither a Goodreads ID nor an ISBN get resolved via Goodreads' auto_complete search (title + author, with a confidence gate) instead of being skipped.

**Architecture:** Extends the existing v1.0 plugin: a pure matcher in `parse.py`, a search step in `worker.fetch_ratings` (new `unmatched` result bucket), authors passed through from `ui.py`, version bump to 1.1.0.

**Tech Stack:** Same as v1.0 — stdlib-only parse/worker, plain-python3 unittest, calibre GUI glue.

## Global Constraints

- Spec (amended for v1.1): `docs/superpowers/specs/2026-07-14-goodreads-rating-plugin-design.md` — the "Title/author search fallback (v1.1)" section is binding.
- Repo root `/Users/toddcooke/IdeaProjects/calibre_goodreads`, branch `main`, commit per task.
- Search endpoint: `https://www.goodreads.com/book/auto_complete?format=json&q={quote_plus(query)}`; query = `"<title> <first author>"` or just the title when no authors. Verified live 2026-07-14: returns a JSON list; no results → `[]`; hits carry `bookId` (digit string), `bookTitleBare`, `title`, `author` (dict with `name`).
- Confidence gate (exact): consider first 5 hits; title tokens (casefold, `\w`-only) must be a list-prefix in either direction; if the calibre book has authors, at least one author's LAST token must appear among the hit author-name tokens; `bookId` must be all digits.
- Result dict gains key `unmatched: [(book_id, title)]`. `skipped` now means "no title at all". Unmatched does NOT increment the consecutive-failure counter; a failed search request DOES.
- A search costs one request: politeness `sleep(delay)` between the search request and the subsequent book-page request.
- `parse.py` stays stdlib-only (`urllib.parse.quote_plus` is stdlib). `worker.py` calibre-lazy as before.
- Books dicts gain optional `'authors': [str, ...]` (absent/None tolerated → `[]`).
- Tests: `python3 -m unittest discover -s tests -v` from repo root. 33 passing now; expected 44 after Task A (+11), 49 after Task B (+6 new, −1 deleted).
- Calibre binaries as in v1.0; calibre must not be running for install/startup checks (`pgrep -x calibre`).
- Version bumps to `(1, 1, 0)` in Task C.

---

### Task A: Search URL + confidence matcher in parse.py

**Files:**
- Create (copy): `tests/fixtures/search_across_the_sand.json`
- Modify: `goodreads_rating/parse.py`
- Modify: `tests/test_parse.py`

**Interfaces:**
- Consumes: existing `parse.py` (unchanged functions stay unchanged).
- Produces: `parse.build_search_url(title, authors) -> str` and `parse.pick_search_match(json_text, title, authors) -> str | None` (Task B imports both).

- [ ] **Step 1: Copy the captured live fixture**

```bash
cp "/private/tmp/claude-501/-Users-toddcooke-IdeaProjects-calibre-goodreads/20e9ee30-a467-4633-b306-375993c25781/scratchpad/search_across_the_sand.json" tests/fixtures/search_across_the_sand.json
```

(1187 bytes; 1 hit: bookId 60012508, bookTitleBare "Across the Sand", author "Hugh Howey". If missing, re-fetch: `curl -s -A 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36' 'https://www.goodreads.com/book/auto_complete?format=json&q=Across%20the%20Sand%20Hugh%20Howey' -o tests/fixtures/search_across_the_sand.json`)

- [ ] **Step 2: Write the failing tests** — append to `tests/test_parse.py`:

```python
class TestBuildSearchUrl(unittest.TestCase):

    def test_title_and_first_author(self):
        self.assertEqual(
            parse.build_search_url('Across the Sand', ['Hugh Howey', 'Other Guy']),
            'https://www.goodreads.com/book/auto_complete?format=json&q=Across+the+Sand+Hugh+Howey')

    def test_title_only_when_no_authors(self):
        self.assertEqual(
            parse.build_search_url('Anathem', []),
            'https://www.goodreads.com/book/auto_complete?format=json&q=Anathem')


class TestPickSearchMatch(unittest.TestCase):

    def hit(self, book_id='123', bare='Wool', author='Hugh Howey'):
        import json as _json
        return _json.dumps([{'bookId': book_id, 'bookTitleBare': bare,
                             'author': {'name': author}}])

    def test_real_fixture_matches(self):
        self.assertEqual(
            parse.pick_search_match(fixture('search_across_the_sand.json'),
                                    'Across the Sand', ['Hugh Howey']),
            '60012508')

    def test_series_suffix_in_calibre_title_matches(self):
        self.assertEqual(
            parse.pick_search_match(self.hit(), 'Wool (Wool Trilogy Series)', ['Hugh Howey']),
            '123')

    def test_wrong_author_rejected(self):
        self.assertIsNone(
            parse.pick_search_match(self.hit(author='Someone Else'), 'Wool', ['Hugh Howey']))

    def test_title_extension_rejected(self):
        self.assertIsNone(
            parse.pick_search_match(self.hit(bare='Burning'), 'Burn', ['Hugh Howey']))

    def test_empty_results(self):
        self.assertIsNone(parse.pick_search_match('[]', 'Wool', ['Hugh Howey']))

    def test_malformed_json(self):
        self.assertIsNone(parse.pick_search_match('not json', 'Wool', ['Hugh Howey']))

    def test_skips_bad_hit_then_matches_next(self):
        import json as _json
        hits = _json.dumps([
            {'bookId': '1', 'bookTitleBare': 'Wool', 'author': {'name': 'Wrong Person'}},
            {'bookId': '2', 'bookTitleBare': 'Wool', 'author': {'name': 'Hugh Howey'}},
        ])
        self.assertEqual(parse.pick_search_match(hits, 'Wool', ['Hugh Howey']), '2')

    def test_no_calibre_authors_matches_on_title_alone(self):
        self.assertEqual(parse.pick_search_match(self.hit(), 'Wool', []), '123')

    def test_non_numeric_book_id_rejected(self):
        self.assertIsNone(
            parse.pick_search_match(self.hit(book_id='abc'), 'Wool', ['Hugh Howey']))
```

- [ ] **Step 3: Run tests to verify the new ones fail**

Run: `python3 -m unittest discover -s tests -v`
Expected: ERROR — `AttributeError: module 'parse' has no attribute 'build_search_url'` (and `pick_search_match`); the existing 33 still pass.

- [ ] **Step 4: Implement** — in `goodreads_rating/parse.py`: add `from urllib.parse import quote_plus` to the top-of-file imports (with `json`/`re`), then append:

```python
SEARCH_URL = 'https://www.goodreads.com/book/auto_complete?format=json&q={}'


def build_search_url(title, authors):
    """Goodreads auto_complete search URL for a title + first author."""
    query = '%s %s' % (title, authors[0]) if authors else title
    return SEARCH_URL.format(quote_plus(query))


def _tokens(s):
    """Lowercased word tokens of a string ('' and None -> [])."""
    if not s:
        return []
    return re.sub(r'[^\w]+', ' ', s.casefold()).split()


def pick_search_match(json_text, title, authors):
    """Goodreads book id from an auto_complete response, or None.

    Accepts a hit only if title tokens match as a prefix in either direction
    AND (when the book has authors) an author surname token appears in the
    hit's author name. Considers the first 5 hits; bookId must be numeric.
    """
    try:
        hits = json.loads(json_text)
    except ValueError:
        return None
    if not isinstance(hits, list):
        return None
    want = _tokens(title)
    if not want:
        return None
    surnames = [_tokens(a)[-1] for a in authors if _tokens(a)]
    for hit in hits[:5]:
        if not isinstance(hit, dict):
            continue
        got = _tokens(hit.get('bookTitleBare') or hit.get('title') or '')
        if not got or (got[:len(want)] != want and want[:len(got)] != got):
            continue
        author = hit.get('author')
        author_tokens = _tokens(author.get('name', '') if isinstance(author, dict) else '')
        if surnames and not any(s in author_tokens for s in surnames):
            continue
        book_id = str(hit.get('bookId') or '')
        if book_id.isdigit():
            return book_id
    return None
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 44 tests (33 + 11).

- [ ] **Step 6: Commit**

```bash
git add goodreads_rating/parse.py tests/test_parse.py tests/fixtures/search_across_the_sand.json
git commit -m "feat: Goodreads search URL and confidence matcher"
```

---

### Task B: Search fallback in the worker

**Files:**
- Modify: `goodreads_rating/worker.py`
- Modify: `tests/test_worker.py`

**Interfaces:**
- Consumes: `parse.build_search_url`, `parse.pick_search_match` (Task A), plus existing parse functions and test helpers (`FakeFetch`, `book()`, `WorkerTestBase`, `LDJSON_PAGE`, `SHOW`, `ISBN`).
- Produces: `fetch_ratings` result dict gains `'unmatched': [(book_id, title)]`; `skipped` now = no-title-at-all; books dicts accept optional `'authors'`. `fetch_ratings_job` unchanged in signature. (Task C's ui.py relies on the `unmatched` key.)

- [ ] **Step 1: Update the `book()` helper** in `tests/test_worker.py` (backward compatible — existing tests untouched):

```python
def book(book_id, title, goodreads_id=None, isbn=None, authors=None):
    return {'book_id': book_id, 'title': title, 'goodreads_id': goodreads_id,
            'isbn': isbn, 'authors': authors or []}
```

Also add near the top, after the `ISBN = ...` line:

```python
SEARCH = 'https://www.goodreads.com/book/auto_complete?format=json&q='
```

- [ ] **Step 2: REPLACE the old skip test and add the new tests.** Delete `test_book_without_identifiers_is_skipped` from `TestFetchRatingsCore` (its behavior changes in v1.1) and add in its place:

```python
    def test_book_without_title_is_skipped(self):
        books = [book(1, '')]
        result, fetch, sleeps = self.run_fetch(books, {})
        self.assertEqual(result['skipped'], [(1, '')])
        self.assertEqual(fetch.calls, [])
        self.assertEqual(sleeps, [])
```

Then append a new test class at the end of the file:

```python
class TestSearchFallback(WorkerTestBase):

    SEARCH_HIT = ('[{"bookId":"60012508","bookTitleBare":"Across the Sand",'
                  '"author":{"name":"Hugh Howey"}}]')

    def test_search_fallback_success_writes_id_back(self):
        books = [book(1, 'Across the Sand', authors=['Hugh Howey'])]
        s_url = SEARCH + 'Across+the+Sand+Hugh+Howey'
        result, fetch, sleeps = self.run_fetch(books, {
            s_url: (s_url, self.SEARCH_HIT),
            SHOW + '60012508': (SHOW + '60012508', LDJSON_PAGE % '4.05'),
        })
        self.assertEqual(result['ratings'], {1: 4.05})
        self.assertEqual(result['new_identifiers'], {1: '60012508'})
        self.assertEqual(result['unmatched'], [])
        self.assertEqual(result['failed'], [])
        self.assertEqual(fetch.calls, [s_url, SHOW + '60012508'])
        self.assertEqual(sleeps, [worker.REQUEST_DELAY])  # between search and page

    def test_search_no_confident_match_reported_unmatched(self):
        books = [book(1, 'Some Obscure Book', authors=['Nobody Real'])]
        s_url = SEARCH + 'Some+Obscure+Book+Nobody+Real'
        result, fetch, sleeps = self.run_fetch(books, {s_url: (s_url, '[]')})
        self.assertEqual(result['unmatched'], [(1, 'Some Obscure Book')])
        self.assertEqual(result['ratings'], {})
        self.assertEqual(result['failed'], [])
        self.assertEqual(fetch.calls, [s_url])

    def test_search_request_failure_is_a_failure(self):
        books = [book(1, 'Some Book', authors=['A Author'])]
        s_url = SEARCH + 'Some+Book+A+Author'
        result, fetch, sleeps = self.run_fetch(
            books, {s_url: [OSError('down'), OSError('still down')]})
        self.assertEqual(len(result['failed']), 1)
        _, _, reason = result['failed'][0]
        self.assertTrue(reason.startswith('search: '), reason)
        self.assertEqual(result['unmatched'], [])

    def test_search_failures_count_toward_rate_limit(self):
        books = [book(i, 'Book %d' % i, authors=['A Author']) for i in range(1, 7)]
        responses = {}
        for i in range(1, 7):
            s_url = SEARCH + ('Book+%d+A+Author' % i)
            responses[s_url] = [OSError('x'), OSError('x')]
        result, fetch, sleeps = self.run_fetch(books, responses)
        self.assertEqual(result['stopped_reason'], 'rate_limited')
        self.assertEqual(len(result['failed']), worker.MAX_CONSECUTIVE_FAILURES)
        self.assertEqual(result['not_attempted'], [(6, 'Book 6')])

    def test_unmatched_does_not_count_toward_rate_limit(self):
        books = [book(i, 'Book %d' % i, authors=['A Author']) for i in range(1, 8)]
        responses = {}
        for i in range(1, 8):
            s_url = SEARCH + ('Book+%d+A+Author' % i)
            responses[s_url] = (s_url, '[]')
        result, fetch, sleeps = self.run_fetch(books, responses)
        self.assertIsNone(result['stopped_reason'])
        self.assertEqual(len(result['unmatched']), 7)
```

- [ ] **Step 3: Run tests — new ones fail**

Run: `python3 -m unittest discover -s tests -v`
Expected: the 5 `TestSearchFallback` tests and `test_book_without_title_is_skipped` FAIL (KeyError on the search URL / `'unmatched'` KeyError / old skip behavior); the rest still pass.

- [ ] **Step 4: Implement.** In `goodreads_rating/worker.py`, extend the parse import (both branches of the try/except) to also import `build_search_url` and `pick_search_match`, then REPLACE the whole `fetch_ratings` function with:

```python
def fetch_ratings(books, fetch, delay=REQUEST_DELAY, sleep=time.sleep,
                  abort=None, log=None, notifications=None):
    """Fetch Goodreads average ratings for a list of book dicts.

    books: [{'book_id': int, 'title': str, 'goodreads_id': str|None,
             'isbn': str|None, 'authors': [str, ...]}]  (authors optional)
    fetch: callable(url) -> (final_url, html); raises on network/HTTP errors.
    """
    result = {
        'ratings': {},
        'new_identifiers': {},
        'skipped': [],
        'unmatched': [],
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
        searched_id = None

        if url is None and not title:
            result['skipped'].append((book_id, title))
            continue

        if notifications is not None:
            notifications.put((i / total, 'Fetching %d of %d: %s' % (i + 1, total, title)))

        if url is None:
            s_url = build_search_url(title, b.get('authors') or [])
            _s_final, s_json, s_err = _fetch_with_retry(fetch, s_url, sleep, delay)
            if s_err is not None:
                consecutive_failures += 1
                result['failed'].append((book_id, title, 'search: %s' % s_err))
                if log is not None:
                    log.error('%s: search: %s' % (title, s_err))
            else:
                searched_id = pick_search_match(s_json, title, b.get('authors') or [])
                if searched_id is None:
                    result['unmatched'].append((book_id, title))
                    if log is not None:
                        log('%s: no confident Goodreads match' % title)
                else:
                    sleep(delay)
                    url = build_url(searched_id, None)

        if url is not None:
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
                        discovered = searched_id or extract_book_id(final_url)
                        if discovered:
                            result['new_identifiers'][book_id] = discovered
                    if log is not None:
                        log.info('%s: %.2f' % (title, rating))

        if i + 1 < total:
            sleep(delay)

    return result
```

(`_fetch_with_retry`, `default_fetcher`, `fetch_ratings_job`, and the constants are unchanged.)

- [ ] **Step 5: Run tests to verify everything passes**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 49 tests (44 + 6 new − 1 deleted).

- [ ] **Step 6: Commit**

```bash
git add goodreads_rating/worker.py tests/test_worker.py
git commit -m "feat: resolve identifier-less books via Goodreads search with confidence gate"
```

---

### Task C: UI authors + unmatched reporting, version 1.1.0, docs, live verify

**Files:**
- Modify: `goodreads_rating/ui.py`
- Modify: `goodreads_rating/__init__.py`
- Modify: `README.md`
- Modify: `scripts/smoke_test.py`

**Interfaces:**
- Consumes: `unmatched` result key and optional `authors` book key from Task B.
- Produces: final v1.1.0 user-facing behavior; nothing downstream.

- [ ] **Step 1: `goodreads_rating/ui.py` — three small edits:**

(a) In `start_update`, add authors to each book dict:

```python
            books.append({
                'book_id': book_id,
                'title': db.field_for('title', book_id) or 'Unknown',
                'goodreads_id': identifiers.get('goodreads'),
                'isbn': identifiers.get('isbn'),
                'authors': list(db.field_for('authors', book_id) or ()),
            })
```

(b) In `show_summary`, after the `skipped` line, change the skipped wording and add unmatched:

```python
        if result['skipped']:
            parts.append('Skipped %d (no title).' % len(result['skipped']))
        if result['unmatched']:
            parts.append('No confident Goodreads match for %d.' % len(result['unmatched']))
```

(c) In the details block, add after the skipped lines:

```python
        details.extend('No match: %s' % title for _id, title in result['unmatched'])
```

- [ ] **Step 2: `goodreads_rating/__init__.py`** — bump `version = (1, 0, 0)` to `version = (1, 1, 0)`.

- [ ] **Step 3: `README.md`** — replace the matching paragraph ("Books are matched by their `goodreads` identifier, ... discards that run's results).") with:

```markdown
Books are matched by their `goodreads` identifier, falling back to ISBN,
falling back to a Goodreads title/author search (a match is accepted only
when the title and an author surname line up — otherwise the book is
reported as "no confident match", never guessed). Successful ISBN and
search matches save the goodreads id back to the book. Requests are
throttled to ~1/second, so large selections take a while; the job is
cancellable (cancelling discards that run's results).
```

- [ ] **Step 4: `scripts/smoke_test.py`** — replace the `books` list and the assertions with:

```python
books = [
    {'book_id': 1, 'title': 'The Catcher in the Rye (by Goodreads id)', 'goodreads_id': '5107', 'isbn': None},
    {'book_id': 2, 'title': 'The Catcher in the Rye (by ISBN)', 'goodreads_id': None, 'isbn': '9780316769488'},
    {'book_id': 3, 'title': 'Across the Sand', 'goodreads_id': None, 'isbn': None, 'authors': ['Hugh Howey']},
    {'book_id': 4, 'title': 'zqxjv qqq nonexistent xyzzy', 'goodreads_id': None, 'isbn': None, 'authors': ['Nobody Realperson']},
]

result = fetch_ratings(books, default_fetcher())
print(result)

assert 1 in result['ratings'] and 0 < result['ratings'][1] <= 5, 'book 1: no plausible rating'
assert 2 in result['ratings'] and 0 < result['ratings'][2] <= 5, 'book 2: no plausible rating'
assert result['new_identifiers'].get(2), 'book 2: expected a discovered goodreads id'
assert 3 in result['ratings'] and 0 < result['ratings'][3] <= 5, 'book 3: search fallback found no rating'
assert result['new_identifiers'].get(3) == '60012508', 'book 3: expected searched goodreads id 60012508'
assert result['unmatched'] == [(4, 'zqxjv qqq nonexistent xyzzy')], 'book 4: expected unmatched'
assert result['failed'] == [], 'expected no failures'
print('SMOKE TEST PASSED')
```

- [ ] **Step 5: Full verification**

```bash
python3 -m unittest discover -s tests -v   # 49 tests, OK
make install                                # Plugin updated: Goodreads Average Rating (1, 1, 0)
make smoke                                  # SMOKE TEST PASSED (live network, 4 books ~5 requests)
```

Then the GUI startup check (calibre NOT running; same procedure as v1.0):

```bash
LOG="/private/tmp/claude-501/-Users-toddcooke-IdeaProjects-calibre-goodreads/20e9ee30-a467-4633-b306-375993c25781/scratchpad/calibre_gui_v11.log"
/Applications/calibre.app/Contents/MacOS/calibre-debug -g > "$LOG" 2>&1 &
CPID=$!
sleep 25
kill $CPID 2>/dev/null
sleep 2
grep -i -B2 -A8 "traceback" "$LOG" || echo "NO TRACEBACKS - plugin loaded cleanly"
```

- [ ] **Step 6: Commit**

```bash
git add goodreads_rating/ui.py goodreads_rating/__init__.py README.md scripts/smoke_test.py
git commit -m "feat: v1.1.0 - surface search fallback in UI, docs, smoke test"
```

---

### Task D (v1.2.0): ISBN-404 falls through to search

**Files:**
- Modify: `goodreads_rating/worker.py`
- Modify: `tests/test_worker.py`
- Modify: `goodreads_rating/__init__.py`
- Modify: `README.md`
- Modify: `scripts/smoke_test.py`

**Interfaces:**
- Consumes: `parse.build_search_url`, `parse.pick_search_match` (unchanged; parse.py is NOT touched in this task).
- Produces: same `fetch_ratings` signature and result-dict keys; new behavior: ISBN-404 → search fall-through; counter resets only on unmatched/success (per final-review recommendation). Version becomes (1, 2, 0).
- IMPORTANT environment constraint: calibre IS RUNNING during this task. Do NOT run `make install`, do NOT launch calibre, do NOT run any `calibre-customize`/`calibre-debug -g` command. Verification = unit suite + `make smoke` only (`calibre-debug -e` is safe alongside a running instance; parse.py is unchanged so the installed 1.1.0 zip satisfies worker's `calibre_plugins` import).

- [ ] **Step 1: Update the two 404 tests in `TestFetchRatingsFailures`** (`tests/test_worker.py`) — ISBN books now fall through to search, so these two must pin the *goodreads-id* 404 behavior instead. REPLACE `test_http_404_does_not_retry` and `test_http_404_on_retry_keeps_friendly_reason` with:

```python
    def test_http_404_on_goodreads_id_fails_without_search(self):
        books = [book(1, 'A', goodreads_id='9')]
        result, fetch, sleeps = self.run_fetch(books, {SHOW + '9': FakeHTTP404()})
        self.assertEqual(result['failed'], [(1, 'A', 'not found on Goodreads (HTTP 404)')])
        self.assertEqual(fetch.calls, [SHOW + '9'])  # no retry, no search

    def test_http_404_on_retry_keeps_friendly_reason(self):
        books = [book(1, 'A', goodreads_id='9')]
        result, fetch, sleeps = self.run_fetch(
            books, {SHOW + '9': [OSError('boom'), FakeHTTP404()]})
        self.assertEqual(result['failed'], [(1, 'A', 'not found on Goodreads (HTTP 404)')])
        self.assertEqual(len(fetch.calls), 2)
```

- [ ] **Step 2: Add the new test class** at the end of `tests/test_worker.py`:

```python
class TestIsbn404FallThrough(WorkerTestBase):

    SEARCH_HIT = ('[{"bookId":"1193883","bookTitleBare":"Burn",'
                  '"author":{"name":"James Patrick Kelly"}}]')

    def test_isbn_404_falls_through_to_search(self):
        books = [book(1, 'Burn', isbn='9780000000999', authors=['James Patrick Kelly'])]
        s_url = SEARCH + 'Burn+James+Patrick+Kelly'
        result, fetch, sleeps = self.run_fetch(books, {
            ISBN + '9780000000999': FakeHTTP404(),
            s_url: (s_url, self.SEARCH_HIT),
            SHOW + '1193883': (SHOW + '1193883', LDJSON_PAGE % '3.95'),
        })
        self.assertEqual(result['ratings'], {1: 3.95})
        self.assertEqual(result['new_identifiers'], {1: '1193883'})
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['unmatched'], [])
        self.assertEqual(fetch.calls, [ISBN + '9780000000999', s_url, SHOW + '1193883'])
        self.assertEqual(sleeps, [worker.REQUEST_DELAY, worker.REQUEST_DELAY])

    def test_isbn_404_then_search_unmatched(self):
        books = [book(1, 'Burn', isbn='9780000000999', authors=['James Patrick Kelly'])]
        s_url = SEARCH + 'Burn+James+Patrick+Kelly'
        result, fetch, sleeps = self.run_fetch(books, {
            ISBN + '9780000000999': FakeHTTP404(),
            s_url: (s_url, '[]'),
        })
        self.assertEqual(result['unmatched'], [(1, 'Burn')])
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['ratings'], {})

    def test_isbn_404_then_search_request_failure(self):
        books = [book(1, 'Burn', isbn='9780000000999', authors=['James Patrick Kelly'])]
        s_url = SEARCH + 'Burn+James+Patrick+Kelly'
        result, fetch, sleeps = self.run_fetch(books, {
            ISBN + '9780000000999': FakeHTTP404(),
            s_url: [OSError('down'), OSError('still down')],
        })
        self.assertEqual(len(result['failed']), 1)
        self.assertTrue(result['failed'][0][2].startswith('search: '))
```

- [ ] **Step 3: Run tests — the three new ones and the two replaced ones FAIL against current code** (ISBN 404 currently records a plain failure; goodreads-id variants pass already — if the goodreads-id ones fail, stop and reassess).

- [ ] **Step 4: Refactor `goodreads_rating/worker.py`.** Add a `NOT_FOUND` constant, use it in `_fetch_with_retry` (both 404 branches), extract per-book processing. REPLACE `fetch_ratings` and `_fetch_with_retry` entirely with:

```python
NOT_FOUND = 'not found on Goodreads (HTTP 404)'


def _resolve_by_search(fetch, sleep, delay, title, authors):
    """Search Goodreads for a book by title/authors.

    Returns (goodreads_id, None, False) on a confident match,
            (None, reason, False) when the search request failed,
            (None, None, True) when nothing matched confidently."""
    s_url = build_search_url(title, authors)
    _final, s_json, s_err = _fetch_with_retry(fetch, s_url, sleep, delay)
    if s_err is not None:
        return None, 'search: %s' % s_err, False
    matched = pick_search_match(s_json, title, authors)
    if matched is None:
        return None, None, True
    return matched, None, False


def _process_book(b, fetch, sleep, delay):
    """Resolve and fetch one book's rating.

    Returns ('rated', rating, discovered_id_or_None), ('failed', reason),
    or ('unmatched',)."""
    title = b['title']
    authors = b.get('authors') or []
    url = build_url(b.get('goodreads_id'), b.get('isbn'))
    searched_id = None

    if url is None:
        searched_id, err, unmatched = _resolve_by_search(fetch, sleep, delay, title, authors)
        if err is not None:
            return ('failed', err)
        if unmatched:
            return ('unmatched',)
        sleep(delay)
        url = build_url(searched_id, None)

    final_url, html, error = _fetch_with_retry(fetch, url, sleep, delay)

    if (error == NOT_FOUND and searched_id is None
            and not b.get('goodreads_id') and title):
        # the stored ISBN is unknown to Goodreads: fall through to search
        sleep(delay)
        searched_id, err, unmatched = _resolve_by_search(fetch, sleep, delay, title, authors)
        if err is not None:
            return ('failed', err)
        if unmatched:
            return ('unmatched',)
        sleep(delay)
        url = build_url(searched_id, None)
        final_url, html, error = _fetch_with_retry(fetch, url, sleep, delay)

    if error is not None:
        return ('failed', error)
    rating = extract_rating(html)
    if rating is None:
        return ('failed', 'could not find a rating on the page')
    discovered = None
    if not b.get('goodreads_id'):
        discovered = searched_id or extract_book_id(final_url)
    return ('rated', rating, discovered)


def fetch_ratings(books, fetch, delay=REQUEST_DELAY, sleep=time.sleep,
                  abort=None, log=None, notifications=None):
    """Fetch Goodreads average ratings for a list of book dicts.

    books: [{'book_id': int, 'title': str, 'goodreads_id': str|None,
             'isbn': str|None, 'authors': [str, ...]}]  (authors optional)
    fetch: callable(url) -> (final_url, html); raises on network/HTTP errors.
    """
    result = {
        'ratings': {},
        'new_identifiers': {},
        'skipped': [],
        'unmatched': [],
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

        if build_url(b.get('goodreads_id'), b.get('isbn')) is None and not title:
            result['skipped'].append((book_id, title))
            continue

        if notifications is not None:
            notifications.put((i / total, 'Fetching %d of %d: %s' % (i + 1, total, title)))

        outcome = _process_book(b, fetch, sleep, delay)
        if outcome[0] == 'failed':
            consecutive_failures += 1
            result['failed'].append((book_id, title, outcome[1]))
            if log is not None:
                log.error('%s: %s' % (title, outcome[1]))
        elif outcome[0] == 'unmatched':
            consecutive_failures = 0
            result['unmatched'].append((book_id, title))
            if log is not None:
                log.info('%s: no confident Goodreads match' % title)
        else:
            consecutive_failures = 0
            result['ratings'][book_id] = outcome[1]
            if outcome[2]:
                result['new_identifiers'][book_id] = outcome[2]
            if log is not None:
                log.info('%s: %.2f' % (title, outcome[1]))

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
            return None, None, NOT_FOUND
        sleep(delay)
        try:
            final_url, html = fetch(url)
            return final_url, html, None
        except Exception as e2:
            if getattr(e2, 'code', None) == 404:
                return None, None, NOT_FOUND
            return None, None, 'fetch failed: %s' % e2
```

(`default_fetcher`, `fetch_ratings_job`, imports, and constants other than the new `NOT_FOUND` are unchanged. Note the deliberate semantics shift, per the final review: the counter now resets only on `unmatched` and `rated` outcomes — a search that answers but whose page fetch fails nets +1, so a search-answers/pages-fail pattern trips the rate-limit guard.)

- [ ] **Step 5: Run the suite**

Run: `python3 -m unittest discover -s tests -v`
Expected: `OK`, 56 tests (53 + 3 new; 2 modified in place).

- [ ] **Step 6: Version + docs + smoke.**
  - `goodreads_rating/__init__.py`: `version = (1, 2, 0)`.
  - `README.md`: in the matching paragraph, after "...never guessed).", insert the sentence: `An ISBN that Goodreads doesn't know (HTTP 404) falls through to the same search.`
  - `scripts/smoke_test.py`: add a 5th book to the list: `{'book_id': 5, 'title': 'Burn', 'goodreads_id': None, 'isbn': '9780000000999', 'authors': ['James Patrick Kelly']},` and two assertions before the final `failed` assert: `assert 5 in result['ratings'] and 0 < result['ratings'][5] <= 5, 'book 5: ISBN-404 fall-through found no rating'` and `assert result['new_identifiers'].get(5) == '1193883', 'book 5: expected searched goodreads id 1193883'`.

- [ ] **Step 7: Verify live** (NO calibre install/launch — calibre is running):

Run: `make smoke`
Expected: `SMOKE TEST PASSED` (now ~8 live requests).

- [ ] **Step 8: Commit**

```bash
git add goodreads_rating/worker.py goodreads_rating/__init__.py tests/test_worker.py README.md scripts/smoke_test.py
git commit -m "feat: v1.2.0 - ISBN-404 falls through to title/author search"
```
