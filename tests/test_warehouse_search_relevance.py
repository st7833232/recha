"""Offline tests for source search result relevance; no real HTTP requests."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "py" / "黄色仓库动态版.py"
spec = importlib.util.spec_from_file_location("warehouse_search_test", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def item(i, title):
    return {"vod_id": str(i), "vod_name": title, "vod_pic": "", "vod_remarks": ""}

class SearchRelevanceTests(TestCase):
    def setUp(self):
        self.spider = module.Spider.__new__(module.Spider)
        self.spider.host = "https://example.invalid"
        self.spider._debug = False
        self.spider._get_headers = Mock(return_value={})
        self.spider._fetch = Mock(return_value="fixture")
        self.spider.session = Mock()
        self.spider.session.get.side_effect = lambda url, **kwargs: SimpleNamespace(
            status_code=200, url=url, text="fixture")
        self.spider._parse_search_list = Mock(return_value=(True, []))
        self.spider._parse_list = Mock(return_value=[])

    def test_primary_removes_unrelated_and_duplicates(self):
        self.spider._parse_search_list.return_value = (True, [
            item(1, "ABC-123"), item(2, "Other movie"), item(1, "ABC-123")])
        answer = self.spider.searchContent("abc123", False)
        self.assertEqual([v["vod_id"] for v in answer["list"]], ["1"])
        self.assertEqual(answer["total"], 1)
        self.spider._fetch.assert_not_called()

    def test_unrelated_primary_and_fallback_return_empty(self):
        self.spider._parse_search_list.return_value = (True, [item(1, "Other movie")])
        self.spider._parse_list.return_value = [item(2, "New movie")]
        answer = self.spider.searchContent("ABC-123", False)
        self.assertEqual(answer["list"], [])
        self.assertEqual(answer["total"], 0)

    def test_fallback_filters_results(self):
        self.spider._parse_search_list.return_value = (True, [item(1, "Other movie")])
        self.spider._parse_list.return_value = [
            item(2, "ＡＢＣ－１２３ sequel"), item(3, "Unrelated")]
        answer = self.spider.searchContent("abc 123", False)
        self.assertEqual([v["vod_id"] for v in answer["list"]], ["2"])
        self.assertEqual(answer["pagecount"], 1)

    def test_traditional_and_simplified_titles_match(self):
        for query, title in [("風流", "风流"), ("风流", "風流"), ("電影", "电影")]:
            self.assertEqual(self.spider._matching_search_items([item(1, title)], query),
                             [item(1, title)])
        self.assertEqual(self.spider._matching_search_items([item(1, "其他電影")], "風流"), [])

    def test_traditional_query_uses_simplified_first(self):
        from urllib.parse import parse_qs, urlparse
        self.spider._parse_search_list.return_value = (True, [item(1, "风流")])
        answer = self.spider.searchContent("風流", False)
        self.assertEqual([v["vod_id"] for v in answer["list"]], ["1"])
        url = self.spider.session.get.call_args.args[0]
        self.assertEqual(parse_qs(urlparse(url).query)["search"], ["风流"])

    def test_original_keyword_is_retried(self):
        self.spider._parse_search_list.side_effect = [
            (True, []), (True, []), (True, [item(1, "風流")])]
        answer = self.spider.searchContent("風流", False)
        self.assertEqual([v["vod_id"] for v in answer["list"]], ["1"])
        from urllib.parse import parse_qs, urlparse
        self.assertEqual(parse_qs(urlparse(self.spider.session.get.call_args.args[0]).query)["search"], ["風流"])

    def test_empty_or_second_page_makes_no_request(self):
        for key, page in [(" ", 1), ("---", 1), ("ABC", 2)]:
            self.assertEqual(self.spider.searchContent(key, False, page)["list"], [])
        self.spider.session.get.assert_not_called()
        self.spider._fetch.assert_not_called()

class ParserFixtureTests(TestCase):
    def setUp(self):
        self.spider = module.Spider.__new__(module.Spider)
        self.spider.host = "https://example.invalid"
        self.spider._debug = False
        self.spider._proxy_url = lambda value: value

    def test_real_parser_handles_empty_list(self):
        found, items = self.spider._parse_search_list(
            '<ul class="stui-vodlist clearfix"></ul>', self.spider.host)
        self.assertTrue(found)
        self.assertEqual(items, [])

    def test_real_parser_distinguishes_missing_scope(self):
        found, items = self.spider._parse_search_list(
            '<html><body>Temporary page</body></html>', self.spider.host)
        self.assertFalse(found)
        self.assertEqual(items, [])

    def test_real_parser_and_filter_on_synthetic_cards(self):
        html = ('<ul class="stui-vodlist clearfix">'
                '<li><a href="/voddetail/1.html" title="Sample 123"></a></li>'
                '<li><a href="/voddetail/2.html" title="Different title"></a></li>'
                '<li><a href="/voddetail/1.html" title="Sample 123"></a></li>'
                '<li><a class="pa-thumb" href="/voddetail/3.html" title="Sample 123 ad"></a></li>'
                '</ul>')
        found, items = self.spider._parse_search_list(html, self.spider.host)
        self.assertTrue(found)
        self.assertEqual(len(items), 2)
        matches = self.spider._matching_search_items(items, "sample123")
        self.assertEqual([v["vod_id"] for v in matches], ["1"])

    def test_query_style_links_are_preserved_and_deduplicated(self):
        html = ('<ul class="stui-vodlist clearfix">'
                '<li><a href="/view?id=123&amp;mode=2" title="Sample 123" data-original="/sample.jpg"></a>'
                '<h4><a href="/view?id=123&amp;mode=2" title="Sample 123">Sample 123</a></h4></li>'
                '<li><a href="/view?id=124" title="Another"></a></li>'
                '<li><a href="https://external.invalid/view?id=125" title="Sample 123"></a></li>'
                '<li><a href="/view" title="Sample 123"></a></li></ul>')
        found, items = self.spider._parse_search_list(html, self.spider.host)
        self.assertTrue(found)
        self.assertEqual([v["vod_id"] for v in items],
                         [self.spider.host + "/view?id=123&mode=2", self.spider.host + "/view?id=124"])
        self.assertEqual(len(self.spider._matching_search_items(items, "sample123")), 1)

    def test_query_result_trailing_slash_preserves_identifier(self):
        html = ('<ul class="stui-vodlist clearfix">'
                '<li><a href="/view/?id=123&amp;mode=2" title="Sample 123"></a>'
                '<h4><a href="/view/?id=123&amp;mode=2" title="Sample 123">Sample 123</a></h4></li>'
                '<li><a href="/view/other?id=124" title="Sample 124"></a></li></ul>')
        reasons = {}
        found, items = self.spider._parse_search_list(html, self.spider.host, diagnostics=reasons)
        self.assertTrue(found)
        self.assertEqual([v["vod_id"] for v in items], [self.spider.host + "/view/?id=123&mode=2"])
        self.assertEqual(reasons["accepted"], 1)
        self.assertEqual(reasons["path_mismatch"], 1)

    def test_opaque_identifier_detail_does_not_rewrite_url(self):
        link = "https://hsck4.26img.com/view?id=123&mode=2"
        self.spider._remember_search_items([item(link, "Sample 123")])
        self.spider._fetch_detail = Mock()
        answer = self.spider.detailContent([link])["list"][0]
        self.assertEqual(answer["vod_id"], link)
        self.assertEqual(answer["vod_name"], "Sample 123")
        self.assertTrue(answer["vod_play_url"].endswith(link))
        self.spider._fetch_detail.assert_not_called()

    def test_query_identifier_rejects_untrusted_origin(self):
        self.assertFalse(self.spider._is_query_result_id("https://external.invalid/view?id=123"))
        self.assertFalse(self.spider._is_query_result_id("https://hsck4.26img.com/view"))
        self.assertFalse(self.spider._is_query_result_id("https://hsck4.26img.com/view?id=123#fragment"))

if __name__ == "__main__":
    main()
