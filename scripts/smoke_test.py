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
