"""Exercise the poster URLs returned to the app, without any HTTP requests."""
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / "py" / "kkys.py"
ASSET = '<script src="//vf.next.example/vod_pc_static_kkdy/js/domainTransformer.js?v=3"></script>'
COVER = "/vod1/vod/cover/20261227/a.webp?size=270&amp;v=2"
IMG = '<img src="/logo_placeholder_vertical.png"><img data-original="' + COVER + '">'
EXPECTED = "https://vres.next.example/vod1/vod/cover/20261227/a.webp?size=270&v=2"


class PosterTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(sys.modules, {"base.spider": SimpleNamespace(Spider=object), "requests": None}):
            self.spider = runpy.run_path(str(SOURCE))["Spider"]()
        self.spider._get = Mock(side_effect=AssertionError("unexpected network request"))

    def test_category_uses_current_asset_domain(self):
        page = ASSET + '<div class="module-item"><a href="/detail/1.html" title="A">' + IMG + '</a></div>'
        result = self.spider._parse_list(page, self.spider.site)
        self.assertEqual(result[0]["vod_pic"], EXPECTED)

    def test_search_fragment_inherits_seed_domain(self):
        card = '<a class="search-result-item" href="/detail/1.html"><span class="title">A</span>' + IMG + '</a>'
        self.spider._search_request = Mock(return_value=(card, self.spider.site + "/search", ASSET))
        self.assertEqual(self.spider.searchContent("A", False)["list"][0]["vod_pic"], EXPECTED)

    def test_detail_uses_current_placeholder_domain(self):
        page = ('<div class="detail-pic"><img src="https://vf.next.example/vod_pc_static_kkdy/'
                'images/p/logo_placeholder_vertical.png"><img data-original="' + COVER + '"></div>')
        self.spider._get = Mock(return_value=page)
        self.assertEqual(self.spider.detailContent(["/detail/1.html"])["list"][0]["vod_pic"], EXPECTED)

    def test_explicit_rdul_has_priority(self):
        resolve = self.spider._page_image_host
        inline = '<script>window.RDUL=["https://custom.example/"]</script>'
        self.assertEqual(resolve(ASSET + inline, self.spider.site), "https://custom.example")
        self.spider._get = Mock(return_value='var RDUL=["https://config.example"]')
        page = ASSET + '<script src="/rdul.js?v=5"></script>'
        for _ in range(2):
            self.assertEqual(resolve(page, self.spider.site), "https://config.example")
        self.spider._get.assert_called_once()

    def test_stale_and_unrelated_assets_do_not_override_fallback(self):
        for url in ("https://vf.jzxjlj.com/vod_pc_static_kkdy/js/a.js",
                    "https://vf.other.example/ads.js",
                    "https://vf.other.example@unrelated.example/vod_pc_static_kkdy/js/a.js"):
            self.assertEqual(self.spider._page_image_host('<script src="' + url + '"></script>',
                                                         self.spider.site), "https://vres.crw279.com")

    def test_absolute_posters(self):
        for src, expected in (("//vres.jzxjlj.com/vod1/a.jpg", "https://vres.next.example/vod1/a.jpg"),
                              ("https://other.example/a.jpg", "https://other.example/a.jpg")):
            page = ASSET + '<a href="/detail/1.html" title="A"><img src="' + src + '"></a>'
            self.assertEqual(self.spider._parse_list(page, self.spider.site)[0]["vod_pic"], expected)
