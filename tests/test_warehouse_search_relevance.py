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

if __name__ == "__main__":
    main()
