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
