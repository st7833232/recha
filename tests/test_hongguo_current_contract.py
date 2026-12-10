# -*- coding: utf-8 -*-
"""Offline CatVod contracts for the currently deployed single-file Spider.
The legacy public-web implementation is tested separately against its pinned revision.
These tests use synthetic responses; no upstream authentication or media is fetched.
"""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / "py" / "红果短剧.py"
spec = importlib.util.spec_from_file_location("hongguo_current_contract", SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
VID = "7699003626647194649"
SID = "123456789"
MEDIA = "https://v1.fqnovelvod.com/test.mp4"


class CurrentContractTests(unittest.TestCase):
    def setUp(self):
        self.spider = module.Spider()

    def test_home_contains_three_main_categories(self):
        result = self.spider.homeContent(True)
        ids = {entry["type_id"] for entry in result["class"]}
        self.assertTrue({"real-drama", "comic-drama", "ai-drama"}.issubset(ids))
        self.assertIsInstance(result["filters"], dict)

    def test_category_only_forwards_supported_filters_and_keeps_posters(self):
        data = {"loaderData": {"category_page": {"recommendList": [
            {"series_id": SID, "series_name": "Example", "series_cover": "https://images.example/cover.jpg"}]}}}
        with patch.object(self.spider, "_router_data", return_value=data) as request:
            result = self.spider.categoryContent("ai-drama", "2", True, {"background": "1", "cat": "../other"})
        self.assertEqual(result["page"], 2)
        self.assertEqual(result["list"][0]["vod_pic"], "https://images.example/cover.jpg")
        url = request.call_args.args[0]
        self.assertIn("category_type=ai-drama", url)
        self.assertIn("page=2", url)
        self.assertIn("background=1", url)
        self.assertNotIn("cat=", url)

    def test_search_preserves_pagination_intro_and_poster(self):
        response = Mock()
        response.json.return_value = {"searchList": [{"video_data": {
            "series_id": SID, "series_title": "Example", "series_intro": "Synopsis",
            "series_cover": "https://images.example/cover.jpg"}}], "totalCount": 30, "totalPages": 3}
        with patch.object(self.spider, "_http", return_value=response) as request:
            result = self.spider.searchContent("Example", False, "2")
        self.assertEqual(result["page"], 2)
        self.assertEqual(result["pagecount"], 3)
        self.assertEqual(result["total"], 30)
        self.assertEqual(result["list"][0]["vod_content"], "Synopsis")
        self.assertEqual(result["list"][0]["vod_pic"], "https://images.example/cover.jpg")
        self.assertEqual(request.call_args.kwargs["params"], {"query": "Example", "page": "2"})

    def test_search_http_error_is_empty(self):
        response = Mock()
        response.raise_for_status.side_effect = module.requests.HTTPError("503")
        with patch.object(self.spider, "_http", return_value=response):
            self.assertEqual(self.spider.searchContent("Example")["list"], [])

    def test_season_title_normalizes_digits_without_confusing_other_seasons(self):
        target = self.spider._season_title("春日来信（第５季）")
        self.assertEqual(target, ("春日来信", 5, "季"))
        self.assertTrue(self.spider._season_matches("春日来信第五季", target))
        self.assertFalse(self.spider._season_matches("春日来信第一季", target))
        self.assertFalse(self.spider._season_matches("春日来信第五部", target))
        self.assertFalse(self.spider._season_matches("春日来信番外第五季", target))
        self.assertEqual(self.spider._season_title("春日来信第十二部"), ("春日来信", 12, "部"))

    def test_season_supplement_keeps_primary_cursor_and_promotes_target(self):
        word = "春日来信第5季"
        old = {"vod_id": "7345678901234567001", "vod_name": "春日来信第一季"}
        wanted = {"vod_id": "7345678901234567005", "vod_name": "春日来信第五季"}
        cursor = {"offset": 20, "general": False, "search_id": "primary"}
        primary = {"page": 1, "pagecount": 2, "limit": 10, "total": 2,
                   "list": [old], "search_source": "app"}
        state = {"source": "app", "seen": {old["vod_id"]}, "pages": {1: primary},
                 "cursors": {1: {}, 2: cursor}, "season_general": False}
        self.spider._app_search_states[word] = state
        with patch.object(self.spider, "_search_dispatch", return_value=primary), \
             patch.object(self.spider, "_app_search_request", return_value=([old, wanted], None, True)) as request:
            result = self.spider._search_season_supplement(word, 1, {})
        self.assertEqual(result["list"], [wanted, old])
        self.assertEqual(state["cursors"][2], cursor)
        self.assertIn(wanted["vod_id"], state["seen"])
        self.assertEqual(request.call_args.args[0], "春日来信第五季")

    def test_season_supplement_does_not_retry_after_rejection(self):
        word = "春日来信第5季"
        primary = {"list": [], "search_source": "catalog", "msg": "APP_SEARCH_HTTP_403"}
        self.spider._app_search_states[word] = {"source": "catalog"}
        with patch.object(self.spider, "_search_dispatch", return_value=primary), \
             patch.object(self.spider, "_app_search_request") as request:
            self.assertEqual(self.spider._search_season_supplement(word, 1, {}), primary)
        request.assert_not_called()

    def test_numeric_season_title_alias_and_year_guard(self):
        base = "实习教师之我把倒数班带成传奇"
        target = self.spider._season_title(base + "6")
        self.assertEqual(target, (base, 6, "季"))
        self.assertTrue(self.spider._season_matches(base + "第六季", target))
        self.assertFalse(self.spider._season_matches(base + "第五季", target))
        self.assertIsNone(self.spider._season_title("校园故事2026"))
        self.assertIsNone(self.spider._season_title("12345"))

    def test_numeric_season_rank_supplement_matches_verified_series_id(self):
        base = "实习教师之我把倒数班带成传奇"
        word = base + "6"
        old = {"vod_id": "7685272666986515480", "vod_name": base}
        primary = {"page": 1, "pagecount": 1, "total": 1, "list": [old]}
        self.spider._app_search_states[word] = {"source": "web"}
        fixture = {"loaderData": {"rank": {"rankList": [
            {"series_id": "7715716794266176537", "series_title": word, "episode_cnt": 153}
        ]}}}
        with patch.object(self.spider, "_search_dispatch", return_value=primary), \
             patch.object(self.spider, "_router_data", side_effect=[
                 {"loaderData": {"rank": {"rankList": [{"series_id": old["vod_id"], "series_title": base}]}}},
                 fixture]) as rank:
            result = self.spider._search_season_supplement(word, 1, {})
        self.assertEqual(result["list"][0]["vod_id"], "7715716794266176537")
        self.assertEqual(result["list"][0]["vod_remarks"], "全153集")
        self.assertEqual(result["list"][1], old)
        self.assertTrue(rank.call_args.args[0].endswith("/rank/new-ai-drama?page=2"))

    def test_verified_public_title_lookup_without_network(self):
        sid = "7715716794266176537"
        for query in ("實習教師之我把倒數班帶成傳奇6",
                      "实习教师之我把倒数班带成传奇6",
                      "實習教師之我把倒數班帶成傳奇第六季",
                      "实习教师之我把倒数班带成传奇第6季",
                      sid, "https://hongguoduanju.com/detail?series_id=" + sid):
            with self.subTest(query=query), patch.object(self.spider, "_http") as request, \
                 patch.object(self.spider, "_router_data", return_value={}):
                result = self.spider.searchContent(query, False, "1")
                self.assertEqual(result["list"][0]["vod_id"], sid)
                self.assertEqual(result["list"][0]["vod_remarks"], "全153集")
                self.assertEqual(result["search_source"], "verified_public_metadata")
                request.assert_not_called()
        self.assertIsNone(self.spider._verified_public_title_search("实习教师之我把倒数班带成传奇5", 1))
        self.assertEqual(self.spider.searchContent(sid, False, "2")["list"], [])

    def test_verified_family_and_partial_titles_keep_upstream_results(self):
        sid = "7715716794266176537"
        first = {"vod_id": "123456789", "vod_name": "实习教师之我把倒数班带成传奇"}
        primary = {"page": 1, "pagecount": 3, "total": 30, "limit": 10, "list": [first]}
        for query in ("實習教師之我把倒數班帶成傳奇", "实习教师之我把倒数班带成传奇",
                      "實習教師", "倒數班", "帶成傳奇", "倒数班带成传奇6", "傳奇第六季"):
            with self.subTest(query=query), patch.object(self.spider, "_search_season_supplement", return_value=primary), \
                 patch.object(self.spider, "_router_data", return_value={}):
                result = self.spider.searchContent(query, False, "1")
                self.assertEqual([row["vod_id"] for row in result["list"]], [first["vod_id"], sid])
                self.assertEqual(result["pagecount"], 3)
                self.assertEqual(result["total"], 30)
        for query in ("倒數班5", "實習教師第五季", "第六季", "6", "教師2026", "不相關"):
            with self.subTest(query=query):
                self.assertIsNone(self.spider._verified_public_title_search(query, 1))
        self.assertIsNone(self.spider._verified_public_title_search("倒數班", 2))

    def test_verified_fragment_survives_upstream_failure_and_deduplicates(self):
        sid = "7715716794266176537"
        with patch.object(self.spider, "_search_season_supplement", side_effect=TimeoutError):
            result = self.spider.searchContent("倒數班", False, "1")
        self.assertEqual([row["vod_id"] for row in result["list"]], [sid])
        existing = {"vod_id": sid, "vod_name": "实习教师之我把倒数班带成传奇6", "vod_pic": "https://example.invalid/cover.jpg"}
        primary = {"page": 1, "pagecount": 2, "total": 2, "limit": 10, "list": [existing]}
        with patch.object(self.spider, "_search_season_supplement", return_value=primary), \
             patch.object(self.spider, "_router_data", return_value={}):
            result = self.spider.searchContent("倒數班", False, "1")
        self.assertEqual(result["list"], [existing])

    def test_verified_search_poster_from_public_detail_and_cached(self):
        sid = "7715716794266176537"
        title = "实习教师之我把倒数班带成传奇6"
        cover = "https://example.invalid/season6.jpg"
        fixture = {"loaderData": {"detail_page": {"seriesDetail": {
            "series_id": sid, "series_name": title, "series_cover": cover,
            "series_intro": "简介", "episode_cnt": 153}}}}
        with patch.object(self.spider, "_router_data", return_value=fixture) as router, \
             patch.object(self.spider, "_resolve_app_v5_list") as media:
            first = self.spider.searchContent(title)
            second = self.spider.searchContent(sid)
            self.assertEqual(first["list"][0]["vod_pic"], cover)
            self.assertEqual(second["list"][0]["vod_content"], "简介")
            router.assert_called_once_with(module.SITE + "/detail?series_id=" + sid)
            media.assert_not_called()

    def test_detail_poster_is_reused_when_search_metadata_missing(self):
        sid = "7715716794266176537"
        item = {"vod_id": sid, "vod_name": "实习教师之我把倒数班带成传奇6",
                "vod_pic": "https://example.invalid/detail.jpg", "vod_content": "简介"}
        with patch.object(self.spider, "_detail_content", return_value={"list": [item]}):
            self.spider.detailContent([sid])
        with patch.object(self.spider, "_router_data") as router:
            result = self.spider.searchContent(sid)
        self.assertEqual(result["list"][0]["vod_pic"], item["vod_pic"])
        router.assert_not_called()

    def test_invalid_episode_does_not_make_network_request(self):
        with patch.object(self.spider, "_http") as request, patch.object(self.spider, "_resolve_app_v5") as resolve:
            result = self.spider.playerContent("360P", "not-an-episode")
        self.assertEqual(result["url"], "")
        request.assert_not_called()
        resolve.assert_not_called()

    def test_invalid_detail_id_does_not_make_network_request(self):
        with patch.object(self.spider, "_http") as request:
            self.assertEqual(self.spider.detailContent(["bad"]), {"list": []})
        request.assert_not_called()

    def test_explicit_public_token_returns_same_episode_without_network(self):
        token = "v1_abcdefgh"
        with patch.object(self.spider, "_http") as request:
            result = self.spider.playerContent("360P", SID + ":" + token + ":1:360P")
        self.assertEqual(result["url"], module.SITE + "/video/public/" + token + "/360p.mp4")
        self.assertEqual(result["parse"], 0)
        request.assert_not_called()

    def test_public_360_preserves_headers_and_disallows_redirects(self):
        response = Mock(status_code=200)
        response.json.return_value = {"code": 0, "main_url": MEDIA}
        with patch.object(self.spider, "_http", return_value=response) as request:
            result = self.spider.playerContent("360P", SID + ":" + VID + ":1:360P")
        self.assertEqual(result["url"], MEDIA)
        self.assertEqual(result["parse"], 0)
        self.assertEqual(result["header"]["Referer"], module.SITE + "/")
        self.assertEqual(request.call_args.kwargs["json"], {"item_id": VID})
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_public_denials_do_not_trigger_other_resolution(self):
        for status in (401, 403, 429, 451):
            with self.subTest(status=status), patch.object(self.spider, "_http", return_value=Mock(status_code=status)), \
                    patch.object(self.spider, "_resolve_app_v5") as resolve:
                result = self.spider.playerContent("360P", VID)
                self.assertEqual(result["url"], "")
                self.assertIn(str(status), result["msg"])
                resolve.assert_not_called()

    def test_untrusted_or_expired_public_media_is_rejected(self):
        for info in (
            {"main_url": "https://evil.fqnovelvod.com.example/test.mp4"},
            {"main_url": "https://v1.fqnovelvod.com:8443/test.mp4"},
            {"main_url": "http://v1.fqnovelvod.com/test.mp4"},
            {"main_url": MEDIA, "url_expire": 1},
            {"main_url": MEDIA, "url_expire": "NaN"},
            {"main_url": MEDIA, "protectedPlayback": True},
            {"main_url": MEDIA, "code": 1},
            {"error": "unavailable"}, [],
        ):
            response = Mock(status_code=200)
            response.json.return_value = info
            with self.subTest(info=info), patch.object(self.spider, "_http", return_value=response), \
                    patch.object(self.spider, "_resolve_app_v5") as resolve:
                self.assertEqual(self.spider.playerContent("360P", VID)["url"], "")
                resolve.assert_not_called()

    def test_detail_web_fallback_preserves_episode_identity(self):
        tokens = ["v1_abcdefgh", "v1_ijklmnop"]
        data = {"loaderData": {"detail_page": {"seriesDetail": {"series_name": "Example",
                "series_intro": "Synopsis", "episode_cnt": 2, "vid_list": tokens}}}}
        with patch.object(self.spider, "_get_identity", side_effect=RuntimeError("offline")), \
                patch.object(self.spider, "_router_data", return_value=data):
            item = self.spider.detailContent([SID])["list"][0]
        self.assertEqual(item["vod_content"], "Synopsis")
        self.assertEqual(item["vod_remarks"], "全2集")
        self.assertEqual(item["vod_play_from"], "360P")
        self.assertEqual(item["vod_play_url"].split("#"), [
            "第1集$" + SID + ":" + tokens[0] + ":1:360P",
            "第2集$" + SID + ":" + tokens[1] + ":2:360P"])

    def test_quality_labels_portrait_and_landscape(self):
        for width, height, expected in ((720, 1280, "720P"), (1920, 1080, "1080P")):
            with self.subTest(width=width, height=height):
                self.assertEqual(module._quality_label({"video_meta": {"vwidth": width, "vheight": height}}), expected)

    def test_proxy_missing_stream_returns_not_found(self):
        self.assertEqual(self.spider.localProxy({"vid": "missing"})[:2], [404, "text/plain"])


if __name__ == "__main__":
    unittest.main()
