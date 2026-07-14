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
    {'book_id': 1, 'title': 'The Catcher in the Rye (by Goodreads id)', 'goodreads_id': '5107', 'isbn': None},
    {'book_id': 2, 'title': 'The Catcher in the Rye (by ISBN)', 'goodreads_id': None, 'isbn': '9780316769488'},
    {'book_id': 3, 'title': 'Across the Sand', 'goodreads_id': None, 'isbn': None, 'authors': ['Hugh Howey']},
    {'book_id': 4, 'title': 'zqxjv qqq nonexistent xyzzy', 'goodreads_id': None, 'isbn': None, 'authors': ['Nobody Realperson']},
    {'book_id': 5, 'title': 'Burn', 'goodreads_id': None, 'isbn': '9780000000999', 'authors': ['James Patrick Kelly']},
]

result = fetch_ratings(books, default_fetcher())
print(result)

assert 1 in result['ratings'] and 0 < result['ratings'][1] <= 5, 'book 1: no plausible rating'
assert 2 in result['ratings'] and 0 < result['ratings'][2] <= 5, 'book 2: no plausible rating'
assert result['new_identifiers'].get(2), 'book 2: expected a discovered goodreads id'
assert 3 in result['ratings'] and 0 < result['ratings'][3] <= 5, 'book 3: search fallback found no rating'
assert result['new_identifiers'].get(3) == '60012508', 'book 3: expected searched goodreads id 60012508'
assert result['unmatched'] == [(4, 'zqxjv qqq nonexistent xyzzy')], 'book 4: expected unmatched'
assert 5 in result['ratings'] and 0 < result['ratings'][5] <= 5, 'book 5: ISBN-404 fall-through found no rating'
assert result['new_identifiers'].get(5) == '1193883', 'book 5: expected searched goodreads id 1193883'
assert result['failed'] == [], 'expected no failures'
print('SMOKE TEST PASSED')
