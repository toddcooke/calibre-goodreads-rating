"""Pure parsing/URL helpers. MUST stay importable without calibre (stdlib only)."""

import json
import re

SHOW_URL = 'https://www.goodreads.com/book/show/{}'
ISBN_URL = 'https://www.goodreads.com/book/isbn/{}'


def build_url(goodreads_id, isbn):
    """URL for a book's Goodreads page, preferring the goodreads id. None if neither."""
    if goodreads_id:
        return SHOW_URL.format(goodreads_id)
    if isbn:
        return ISBN_URL.format(isbn)
    return None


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
