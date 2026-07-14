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
            if getattr(e2, 'code', None) == 404:
                return None, None, 'not found on Goodreads (HTTP 404)'
            return None, None, 'fetch failed: %s' % e2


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
