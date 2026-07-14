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
