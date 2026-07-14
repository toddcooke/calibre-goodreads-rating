"""Pure parsing/URL helpers. MUST stay importable without calibre (stdlib only)."""

import json
import re
from urllib.parse import quote_plus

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


def _surname(author):
    """Surname token of an author string; handles 'Last, First' storage."""
    head = author.split(',')[0] if ',' in author else author
    tokens = _tokens(head)
    return tokens[-1] if tokens else None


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
    surnames = [s for s in (_surname(a) for a in authors) if s]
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
