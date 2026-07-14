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
SEARCH = 'https://www.goodreads.com/book/auto_complete?format=json&q='


def book(book_id, title, goodreads_id=None, isbn=None, authors=None):
    return {'book_id': book_id, 'title': title, 'goodreads_id': goodreads_id,
            'isbn': isbn, 'authors': authors or []}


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

    def test_book_without_title_is_skipped(self):
        books = [book(1, '')]
        result, fetch, sleeps = self.run_fetch(books, {})
        self.assertEqual(result['skipped'], [(1, '')])
        self.assertEqual(fetch.calls, [])
        self.assertEqual(sleeps, [])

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

    def test_answered_search_resets_failure_counter(self):
        # 4 search failures, then an answered-but-unmatched search, then 4 more
        # failures: never 5 consecutive, so no rate-limit stop.
        books = ([book(i, 'Book %d' % i, authors=['A Author']) for i in range(1, 5)] +
                 [book(5, 'Book 5', authors=['A Author'])] +
                 [book(i, 'Book %d' % i, authors=['A Author']) for i in range(6, 10)])
        responses = {}
        for i in list(range(1, 5)) + list(range(6, 10)):
            responses[SEARCH + ('Book+%d+A+Author' % i)] = [OSError('x'), OSError('x')]
        responses[SEARCH + 'Book+5+A+Author'] = (SEARCH + 'Book+5+A+Author', '[]')
        result, fetch, sleeps = self.run_fetch(books, responses)
        self.assertIsNone(result['stopped_reason'])
        self.assertEqual(len(result['failed']), 8)
        self.assertEqual(result['unmatched'], [(5, 'Book 5')])
        self.assertEqual(result['not_attempted'], [])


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


class TestJobGlue(unittest.TestCase):

    def test_module_imports_without_calibre(self):
        # worker was imported at module load without calibre on the path;
        # the calibre-facing helpers must exist and stay lazy.
        self.assertTrue(callable(worker.fetch_ratings_job))
        self.assertTrue(callable(worker.default_fetcher))
        # laziness verified directly: merely importing worker must not have
        # pulled calibre into the process
        self.assertNotIn('calibre', sys.modules)


if __name__ == '__main__':
    unittest.main()
