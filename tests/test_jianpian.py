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

    def test_filters_and_category(self):
        with patch.object(self.s, "_api", return_value=("https://example.com", {"data": []})) as api:
            self.s.categoryContent("2", "2", True, {"year":"162", "area":"6", "sort":"hot"})
            params = api.call_args.args[1]
            self.assertEqual((params["fcate_pid"],params["page"],params["year"],params["area"]),("2",2,"162","6"))
            self.assertFalse(any(not v["n"] for r in m.FILTERS["67"] for v in r["value"]))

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
