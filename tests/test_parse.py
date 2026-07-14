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
