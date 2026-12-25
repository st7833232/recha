"""Offline tests for movie year menus and the requests built from them."""
import json
import runpy
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def load_spider(filename):
    base = ModuleType("base.spider")
    base.Spider = object
    http = Mock()
    http.get.return_value.json.return_value = {"data": {"list": []}}
    with patch.dict(sys.modules, {"base.spider": base, "requests": http}), patch.object(sys, "path", sys.path[:]):
        spider = runpy.run_path(str(ROOT / "py" / filename))["Spider"]()
        spider.init("")
    return spider, http


def years(spider, tid):
    groups = spider.homeContent(True)["filters"][tid]
    return next(row["value"] for row in groups if row["key"] == "year")


class MovieYears(unittest.TestCase):
    def test_movie_config(self):
        sites = json.loads((ROOT / "wang-movie.json").read_text(encoding="utf-8"))["sites"]
        for api in ("./py/kkys.py", "./py/哔哩.py"):
            self.assertEqual(next(s for s in sites if s["api"] == api)["filterable"], 1)

    def test_kkys_categories_without_short_drama(self):
        spider, _ = load_spider("kkys.py")
        expected = ["1", "2", "3", "4"]
        for enabled in (False, True):
            home = spider.homeContent(enabled)
            self.assertEqual([item["type_id"] for item in home["class"]], expected)
            if enabled:
                self.assertEqual(set(home["filters"]), set(expected))

    def test_kkys_menu_and_route(self):
        spider, _ = load_spider("kkys.py")
        spider._get = Mock(return_value="")
        for tid in ("1", "2", "3", "4"):
            with self.subTest(tid=tid):
                options = years(spider, tid)
                self.assertEqual([v["n"] for v in options[:3]], ["全部", "2027", "2026"])
                self.assertEqual(sum(v["v"] == "2027" for v in options), 1)
                spider.categoryContent(tid, 1, True, {"year": options[1]["v"]})
                self.assertEqual(urlsplit(spider._get.call_args[0][0]).path, f"/show/{tid}----2027-3-1.html")
        spider.categoryContent("1", 2, True, {"year": "2010_2019", "sort": "2"})
        self.assertEqual(urlsplit(spider._get.call_args[0][0]).path, "/show/1----2010_2019-2-2.html")

    def test_bili_year_with_other_filters(self):
        spider, http = load_spider("哔哩.py")
        for tid in ("1", "4"):
            with self.subTest(tid=tid):
                options = years(spider, tid)
                self.assertEqual([v["n"] for v in options[:4]], ["全部", "2027", "2026", "2025"])
                self.assertEqual(options[2]["v"], "[2026,2027)")
                spider.categoryContent(tid, 2, True, {"is_finish": "0", "year": options[1]["v"]})
                query = parse_qs(urlsplit(http.get.call_args[0][0]).query)
                self.assertEqual(query["year"], ["[2027,2028)"])
                self.assertEqual(query["is_finish"], ["0"])
                self.assertEqual(query["page"], ["2"])
        for tid in ("2", "5", "7"):
            groups = spider.homeContent(True)["filters"][tid]
            self.assertFalse(any(v["n"] == "2027" for row in groups for v in row["value"]))


if __name__ == "__main__":
    unittest.main()
