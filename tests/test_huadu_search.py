"""Offline contract tests for search relevance and pagination (no network)."""
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "py" / "花都影视(关梯).py"

def load_spider():
    base = types.ModuleType("base")
    spider = types.ModuleType("base.spider")
    spider.Spider = type("BaseSpider", (), {})
    with patch.dict(sys.modules, {"base": base, "base.spider": spider}):
        spec = importlib.util.spec_from_file_location("huadu_search_test", SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.Spider

def card(i, title):
    return f'<li><a class="stui-vodlist__thumb" href="/voddetail/{i}.html" title="{title}" data-original="/poster.jpg"></a></li>'

class SearchTests(unittest.TestCase):
    def setUp(self):
        self.spider = load_spider()()
        self.spider.host = "https://example.invalid/"
        self.spider.ua = "test"
        self.spider.search_pages = {}
        self.requests = []
        self.first = self.spider.host + "vodsearch/-------------.html?wd=ABC-123"
        self.second = self.spider.host + "vodsearch/----------2---.html?wd=ABC-123"
        self.pages = {
            self.first: card(1, "ABC 123") + card(2, "Unrelated movie")
                        + '<a href="/vodsearch/----------2---.html?wd=ABC-123">下一页</a>',
            self.second: card(1, "ABC 123") + card(3, "ABC-123 sequel") + card(4, "Another movie"),
        }
        def get(url, **kwargs):
            self.requests.append(url)
            return self.pages.get(url, "")
        self.spider._get = get

    def test_relevance_and_real_pagination(self):
        first = self.spider.searchContentPage("ABC-123", False, 1)
        self.assertEqual([v["vod_name"] for v in first["list"]], ["ABC 123"])
        self.assertEqual(first["pagecount"], 2)
        second = self.spider.searchContentPage("ABC-123", False, 2)
        self.assertEqual([v["vod_name"] for v in second["list"]], ["ABC-123 sequel"])
        self.assertEqual(second["pagecount"], 2)
        self.assertEqual(self.requests, [self.first, self.second])
        self.assertEqual(self.spider.searchContentPage("ABC-123", False, 3)["list"], [])
        self.assertEqual(len(self.requests), 2)

    def test_rejects_unrelated_and_blank_queries(self):
        self.assertFalse(self.spider._search_matches({"vod_name": "Other movie"}, "ABC-123"))
        self.assertTrue(self.spider._search_matches({"vod_name": "ＡＢＣ－１２３"}, "abc123"))
        self.assertFalse(self.spider._search_matches({"vod_name": "ABC movie"}, "ABC 123"))
        self.assertEqual(self.spider.searchContentPage(" ", False, 1)["list"], [])
        self.assertEqual(self.requests, [])

    def test_rejects_unrelated_pagination(self):
        self.pages[self.first] = card(1, "ABC 123") + '<a href="/vodsearch/----------2---.html?wd=OTHER">下一页</a>'
        self.assertEqual(self.spider.searchContentPage("ABC-123", False, 1)["pagecount"], 1)

if __name__ == "__main__":
    unittest.main()
