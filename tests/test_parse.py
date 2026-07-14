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


LDJSON_TEMPLATE = ('<html><script type="application/ld+json">'
                   '{"@type":"Book","aggregateRating":{"@type":"AggregateRating","ratingValue":%s}}'
                   '</script></html>')


class TestExtractRating(unittest.TestCase):

    def test_jsonld_page(self):
        self.assertEqual(parse.extract_rating(fixture('book_page.html')), 3.8)

    def test_fallback_next_data(self):
        self.assertEqual(parse.extract_rating(fixture('book_page_no_ldjson.html')), 3.8)

    def test_garbage_returns_none(self):
        self.assertIsNone(parse.extract_rating(fixture('garbage.html')))

    def test_zero_rating_rejected(self):
        self.assertIsNone(parse.extract_rating(LDJSON_TEMPLATE % '0'))

    def test_rating_above_five_rejected(self):
        self.assertIsNone(parse.extract_rating(LDJSON_TEMPLATE % '9.9'))

    def test_string_rating_value_accepted(self):
        self.assertEqual(parse.extract_rating(LDJSON_TEMPLATE % '"4.1"'), 4.1)

    def test_malformed_jsonld_falls_back(self):
        html = ('<html><script type="application/ld+json">{not json'
                '</script><script>{"averageRating":4.4}</script></html>')
        self.assertEqual(parse.extract_rating(html), 4.4)

    @unittest.skipUnless(os.path.exists(os.path.join(FIXTURES, 'real_book_page.html')),
                         'real page fixture not present')
    def test_real_full_page(self):
        self.assertEqual(parse.extract_rating(fixture('real_book_page.html')), 3.8)

    def test_list_wrapped_jsonld(self):
        html = ('<html><script type="application/ld+json">'
                '[{"@type":"BreadcrumbList"},{"@type":"Book","aggregateRating":{"ratingValue":4.1}}]'
                '</script></html>')
        self.assertEqual(parse.extract_rating(html), 4.1)

    def test_implausible_jsonld_falls_back_to_regex(self):
        html = ('<html><script type="application/ld+json">'
                '{"@type":"Book","aggregateRating":{"ratingValue":0}}'
                '</script><script>{"averageRating":4.4}</script></html>')
        self.assertEqual(parse.extract_rating(html), 4.4)


class TestExtractBookId(unittest.TestCase):

    def test_dot_slug(self):
        self.assertEqual(parse.extract_book_id(
            'https://www.goodreads.com/book/show/7178.The_Catcher_in_the_Rye'), '7178')

    def test_hyphen_slug(self):
        self.assertEqual(parse.extract_book_id(
            'https://www.goodreads.com/book/show/17830588-the-mortal-religion'), '17830588')

    def test_bare_id(self):
        self.assertEqual(parse.extract_book_id('https://www.goodreads.com/book/show/5107'), '5107')

    def test_non_book_url(self):
        self.assertIsNone(parse.extract_book_id('https://www.goodreads.com/book/isbn/12345'))

    def test_none_url(self):
        self.assertIsNone(parse.extract_book_id(None))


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

    def test_comma_reversed_author_matches(self):
        self.assertEqual(
            parse.pick_search_match(self.hit(author='Ursula K. Le Guin'),
                                    'Wool', ['Le Guin, Ursula K.']),
            '123')

    def test_comma_reversed_initial_is_not_corroboration(self):
        self.assertIsNone(
            parse.pick_search_match(self.hit(author='Philip K. Dick'),
                                    'Wool', ['Le Guin, Ursula K.']))

    def test_comma_reversed_given_name_is_not_corroboration(self):
        self.assertIsNone(
            parse.pick_search_match(self.hit(author='Stephen Fry'),
                                    'Wool', ['King, Stephen']))


if __name__ == '__main__':
    unittest.main()
