"""Offline Android WebHTV regressions. Run with Python 3 and requests."""
import ast
import importlib.util
import json
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import patch

import requests


PATH = Path(__file__).resolve().parents[1] / 'py' / 'huangguoai.py'


class Base:
    def getProxyUrl(self):
        return 'http://127.0.0.1:9978/proxy?do=py'


def load():
    spec = importlib.util.spec_from_file_location('hg_android_test', PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'base.spider': types.SimpleNamespace(Spider=Base)}):
        spec.loader.exec_module(module)
    return module


HG = load()


def reply(body, status=200):
    r = requests.Response()
    r.status_code = status
    r._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return r


def newest(vid, next_page=None):
    html = ('<div class="hg-card-grid"><div class="hg-drama-card">'
            '<a href="/video/{0}/" class="hg-drama-card__cover-link">'
            '<img data-src="//pic.example.org/{0}.jpg"></a>'
            '<a class="hg-drama-card__title" href="/video/{0}/">片名 {0}</a>'
            '</div></div>').format(vid)
    if next_page:
        html += '<a href="/newest/%s/">下一頁</a>' % next_page
    return html


class HomeTests(unittest.TestCase):
    def setUp(self):
        self.sp = HG.Spider()
        with patch.dict('os.environ', ANDROID_ROOT='/system'):
            self.sp.init('')
        self.addCleanup(self.sp.destroy)
        fake = patch.object(requests.Session, 'request', return_value=reply('', 403))
        self.http = fake.start()
        self.addCleanup(fake.stop)

    def test_android_runtime(self):
        ast.parse(PATH.read_text(encoding='utf8'), feature_version=(3, 10))
        self.assertEqual(self.sp._proxy_mode, 'android')
        self.assertEqual(self.sp._cover_mode, 'proxy')

    def test_stalled_network_cannot_hide_categories(self):
        gate = threading.Event()
        finished = threading.Event()
        output = []

        def stall(*args, **kw):
            gate.wait(4)
            raise requests.Timeout()

        def android():
            output.append(json.dumps(self.sp.homeContent(True)))
            output.append(json.dumps(self.sp.homeVideoContent()))
            finished.set()

        self.http.side_effect = stall
        self.sp.HOME_WAIT = 0.15
        t = threading.Thread(target=android, daemon=True)
        t.start()
        try:
            self.assertTrue(finished.wait(1.5))
            self.assertEqual(len(json.loads(output[0])['class']), 6)
            self.assertEqual(json.loads(output[1])['list'], [])
        finally:
            gate.set()
            t.join(2)
            job = getattr(self.sp, '_home_job', None)
            if job:
                job.result(timeout=2)

    def test_blocked_api_uses_public_page_and_pins_pagination(self):
        def request(method, url, **kwargs):
            if url.endswith('/newest'):
                return reply(newest(1, 2))
            if url.endswith('/newest/2/'):
                return reply(newest(2))
            return reply('', 403)

        self.http.side_effect = request
        self.assertEqual(len(self.sp.homeContent(True)['class']), 6)
        first = self.sp.homeVideoContent()
        self.assertEqual([x['vod_id'] for x in first['list']], ['1'])
        self.assertEqual(first['list'][0]['vod_name'], '片名 1')
        self.assertTrue(first['list'][0]['vod_pic'].startswith('http://127.0.0.1:9978/'))
        self.assertEqual(first['pagecount'], 2)
        self.assertEqual(self.sp.categoryContent('all', '1'), first)
        second = self.sp.categoryContent('all', '2')
        self.assertEqual(second['list'][0]['vod_id'], '2')
        self.assertEqual(second['pagecount'], 2)
        self.assertEqual(self.http.call_count, 4)

    def test_api_success_in_one_request(self):
        self.http.return_value = reply({'data': {'items': [
            {'id': 91, 'title': '測試', 'cate_id': 24, 'tags': ['都市']}]}})
        home = self.sp.homeContent(True)
        self.assertIn({'n': '都市', 'v': '都市'}, home['filters']['24'][1]['value'])
        self.assertEqual(self.sp.homeVideoContent()['list'][0]['vod_id'], '91')
        self.assertEqual(self.http.call_count, 1)

    def test_empty_edge_retries_direct_api_and_tolerates_bad_counts(self):
        self.http.side_effect = [reply({'data': {'items': []}}), reply({'data': {
            'list': [{'video_id': '21', 'title': '測試', 'episode_count': '連載中'}],
            'pagination': {'pages': '?'}}})]
        self.assertEqual(len(self.sp.homeContent(True)['class']), 6)
        self.assertEqual(self.sp.homeVideoContent()['list'][0]['vod_id'], '21')
        self.assertEqual(self.http.call_count, 2)
        self.assertTrue(self.http.call_args.args[1].endswith('/api/videos?page=1&size=20'))

    def test_bad_gateway_html_never_becomes_a_video(self):
        self.http.return_value = reply('<html><title>Access denied</title></html>')
        self.assertEqual(len(self.sp.homeContent(True)['class']), 6)
        self.assertEqual(self.sp.homeVideoContent()['list'], [])
        self.assertEqual(self.http.call_count, 3)

    def test_thread_failure_still_produces_a_valid_menu(self):
        with patch.object(threading.Thread, 'start', side_effect=RuntimeError('unavailable')):
            self.assertEqual(len(self.sp.homeContent(True)['class']), 6)
            self.assertEqual(self.sp.homeVideoContent()['list'], [])
        self.http.assert_not_called()

    def test_all_unavailable_preserves_menu_and_allows_retry(self):
        home = self.sp.homeContent(True)
        self.assertIn('all', [x['type_id'] for x in home['class']])
        self.assertEqual(self.sp.homeVideoContent()['list'], [])
        self.assertIn('403', self.sp.action('diagnostics')['last_api_error'])
        self.http.return_value = reply({'data': {'items': [{'id': 42, 'title': '重試'}]}})
        self.assertEqual(self.sp.categoryContent('all', 1)['list'][0]['vod_id'], '42')

    def test_ios_keeps_api_and_filter_flow(self):
        self.sp.destroy()
        self.sp.init({'proxy_mode': 'self'})
        with patch.object(self.sp, '_tag_filter_options', return_value={}) as options:
            self.sp.homeContent(True)
            options.assert_called_once()
        self.http.return_value = reply({'data': {'items': [{'id': 18, 'title': '正常'}]}})
        self.assertEqual(self.sp.homeVideoContent()['list'][0]['vod_id'], '18')
        self.assertEqual(self.http.call_count, 1)


if __name__ == '__main__':
    unittest.main()
