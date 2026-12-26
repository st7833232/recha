import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

base = types.ModuleType("base")
base.spider = types.ModuleType("base.spider")
base.spider.Spider = type("BaseSpider", (), {})
sys.modules["base"] = base
sys.modules["base.spider"] = base.spider
spec = importlib.util.spec_from_file_location("jianpian", Path(__file__).resolve().parents[1]/"py"/"jianpian.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class SourceTests(unittest.TestCase):
    def setUp(self):
        self.s = m.Spider()

    def test_web_page_size_and_order(self):
        items = [{"id": i, "title": str(i)} for i in range(15, 0, -1)]
        with patch.object(self.s, "_api", return_value=("https://example.org", {"data": items})) as api:
            page = self.s.categoryContent("1", 1)
            self.assertEqual(page["limit"], 15)
            self.assertEqual(page["pagecount"], 2)
            self.assertEqual([x["vod_id"] for x in page["list"]], [str(x["id"]) for x in items])
            self.assertEqual(api.call_args.args[1], dict(fcate_pid="1", category_id="", page=1,
                             limit=15, sort="", type="", area="", year=""))
            self.s.categoryContent("1", 2, True, {"sort": "update", "year": "162"})
            self.assertEqual(api.call_args.args[1]["sort"], "update")
            self.assertEqual(api.call_args.args[1]["page"], 2)

    def test_home_uses_recommendations_in_section_order(self):
        cards = [{"id": i, "title": str(i)} for i in range(1, 10)]
        feed = {"20": cards[:8], "24": [cards[0], cards[8]]}
        with patch.object(self.s, "_api", return_value=("https://example.org", {"data": feed})) as api:
            home = self.s.homeContent(True)
            self.assertEqual(api.call_args.args[0], "/api/dyTag/hand_data")
            self.assertEqual(str(api.call_args.args[1]["category_id"]), "88")
            self.assertEqual([x["vod_id"] for x in home["list"]], list("1234569"))

    def test_filters_and_category(self):
        with patch.object(self.s, "_api", return_value=("https://example.com", {"data": []})) as api:
            self.s.categoryContent("2", "2", True, {"year":"162", "area":"6", "sort":"hot"})
            params = api.call_args.args[1]
            self.assertEqual((params["fcate_pid"],params["page"],params["year"],params["area"]),("2",2,"162","6"))
            self.assertFalse(any(not v["n"] for r in m.FILTERS["67"] for v in r["value"]))

    def test_all_titles_and_short_list_use_blank_web_filters(self):
        with patch.object(self.s, "_api", return_value=("host", {"data": []})) as api:
            for tid, parent in (("0", ""), ("67", "67")):
                self.s.categoryContent(tid, 1, True, {})
                params = api.call_args.args[1]
                self.assertEqual(params["fcate_pid"], parent)
                for key in ("category_id", "sort", "year", "area", "type"):
                    self.assertEqual(params[key], "")

    def test_netflix_preview_has_its_own_cache(self):
        feed = {"70": [{"id": 1, "title": "movie"}]}
        with patch.object(self.s, "_api", return_value=("host", {"data": feed})) as api:
            self.s.categoryContent("99", 1)["list"].clear()
            self.assertEqual(self.s.categoryContent("99", 1)["list"][0]["vod_id"], "1")
            self.assertEqual(self.s.categoryContent("99", 2)["list"], [])
            api.assert_called_once_with("/api/dyTag/hand_data", {"category_id": "99"}, "home")

    def test_pending_year_does_not_fall_back_to_unfiltered_results(self):
        for tid in ("0", "1", "2", "3", "4", "50"):
            row = next(r for r in m.FILTERS[tid] if r["key"] == "year")
            self.assertEqual([v["n"] for v in row["value"][:3]], ["全部", "2027", "2026"])
            options = [{"key": "year", "data": [{"id": 162, "name": "2026"}]}]
            with patch.object(self.s, "_api", return_value=("host", {"data": options})) as api:
                result = self.s.categoryContent(tid, 1, True, {"year": row["value"][1]["v"]})
                self.assertEqual(result["list"], [])
                self.assertIn("2027", result["msg"])
                api.assert_called_once_with("/api/crumb/filterOptions", {"fcate_pid": "" if tid == "0" else tid}, "options")

    def test_year_uses_upstream_id_and_preserves_filters(self):
        options = [{"key": "year", "data": [{"name": "2027", "id": 987}]}]
        with patch.object(self.s, "_api", side_effect=[("host", {"data": options}),
                          ("host", {"data": []}), ("host", {"data": []})]) as api:
            for page in (1, 2):
                self.s.categoryContent("2", page, True, {"year": "2027", "sort": "rating", "area": "6"})
                params = api.call_args.args[1]
                self.assertEqual((params["year"], params["sort"], params["area"]), ("987", "rating", "6"))
            self.assertEqual(api.call_count, 3)

    def test_short_category(self):
        with patch.object(self.s, "_api", return_value=("https://example.com", {"data": []})) as api:
            self.s.categoryContent("67", 1, True, {"category_id":"70"})
            self.assertEqual(api.call_args.args[0],"/api/crumb/shortList")
            self.assertEqual(api.call_args.args[1]["category_id"],"70")

    def test_search_posters_and_pagination(self):
        payload = {"data":[{"id":123,"title":"測試","thumbnail":"/img.jpg","years":[{"year":"2026"}],"score":8}], "total":21}
        with patch.object(self.s,"_api",return_value=("https://example.com",payload)), patch.object(self.s,"_image_root",return_value="https://cdn.example.com"):
            out=self.s.searchContent("測試",False,2)
        self.assertEqual(out["pagecount"],3)
        self.assertEqual(out["list"][0]["vod_pic"],"https://cdn.example.com/img.jpg")
        self.assertEqual(out["list"][0]["vod_year"],"2026")

    def test_detail_lines_and_native_player(self):
        ep={"source_name":"第1集","url":"https://example.com/one.m3u8"}
        bad={"source_name":"第2集","url":"ftp://example.com/two"}
        payload={"data":{"title":"測試","description":"簡介","thumbnail":"https://example.com/a.jpg","source_list_source":[{"name":"A","source_list":[ep,bad]}],"vip_source_list_source":[{"name":"A","source_list":[ep]},{"name":"B","source_list":[{"source_name":"第1集","url":"https://example.com/other.mp4"}]}]}}
        with patch.object(self.s,"_api",return_value=("https://example.com",payload)):
            vod=self.s.detailContent(["123"])["list"][0]
        self.assertEqual(vod["vod_play_from"],"A$$$B")
        self.assertNotIn("ftp:",vod["vod_play_url"])
        self.assertEqual(vod["vod_content"],"簡介")
        self.assertEqual(self.s.playerContent("A",ep["url"])["parse"],0)
        self.assertEqual(self.s.playerContent("A",bad["url"])["url"],"")

    def test_short_detail(self):
        payload={"data":{"title":"短劇","playlist":[{"title":"第1集","source_config_name":"短劇線","url":"https://example.com/one.mp4"}]}}
        with patch.object(self.s,"_api",return_value=("https://example.com",payload)) as api:
            vod=self.s.detailContent(["123@67"])["list"][0]
        self.assertEqual(api.call_args.args[0],"/api/detail")
        self.assertEqual(vod["vod_id"],"123@67")
        self.assertEqual(vod["vod_play_from"],"短劇線")

    def test_failure(self):
        with patch.object(self.s,"_request",side_effect=ValueError("network")):
            self.assertEqual(self.s.searchContent("測試")["list"],[])
        self.assertEqual(self.s.playerContent("", "tvbox-xg:ftp://example.com")["url"],"")

if __name__ == "__main__":
    unittest.main()
