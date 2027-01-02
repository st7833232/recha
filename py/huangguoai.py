# -*- coding: utf-8 -*-
"""黃果短劇 / TVBox + WebHTV compatible Python spider (2026-12).

Aligned with upstream API protocols (cate_id, hot_window, is_original, ranks)
and supports iOS Base64/file AES-CBC cover decryption and robust filter parsing.
"""
import re
import sys
import os
import base64
import hashlib
import tempfile
import threading
import secrets
import json
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse, urlsplit, parse_qs

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    sys.path.append('..')
    from base.spider import Spider as BaseSpider


_IMG_KEY = b'f5d965df75336270'
_IMG_IV = b'97b60394abc2fbe1'


def _gf_mul(a, b):
    out = 0
    for _ in range(8):
        if b & 1:
            out ^= a
        a = ((a << 1) ^ (0x1b if a & 128 else 0)) & 255
        b >>= 1
    return out


def _make_sboxes():
    sb = []
    for v in range(256):
        inverse = next((w for w in range(1, 256) if _gf_mul(v, w) == 1), 0) if v else 0
        t = inverse
        t ^= ((inverse << 1) | (inverse >> 7)) & 255
        t ^= ((inverse << 2) | (inverse >> 6)) & 255
        t ^= ((inverse << 3) | (inverse >> 5)) & 255
        t ^= ((inverse << 4) | (inverse >> 4)) & 255
        sb.append(t ^ 0x63)
    inv = [0] * 256
    for i, x in enumerate(sb):
        inv[x] = i
    return tuple(sb), tuple(inv)


_SBOX, _INVSBOX = _make_sboxes()
_MUL = {k: bytes(_gf_mul(x, k) for x in range(256)) for k in (9, 11, 13, 14)}


def _expand_key(key):
    words = list(key)
    rcon = 1
    while len(words) < 176:
        t = words[-4:]
        if len(words) % 16 == 0:
            t = [_SBOX[t[1]] ^ rcon, _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
            rcon = _gf_mul(rcon, 2)
        base = words[-16:-12]
        words.extend(base[i] ^ t[i] for i in range(4))
    return [words[i:i + 16] for i in range(0, 176, 16)]


_AES_ROUNDS = _expand_key(_IMG_KEY)


def _inv_shift(s):
    for row in range(1, 4):
        old = [s[row + 4 * col] for col in range(4)]
        for col in range(4):
            s[row + 4 * col] = old[(col - row) % 4]


def _aes_decrypt_block(block):
    state = list(block)
    keys = _AES_ROUNDS
    for i in range(16):
        state[i] ^= keys[10][i]
    for rnd in range(9, -1, -1):
        _inv_shift(state)
        state = [_INVSBOX[v] for v in state]
        for i in range(16):
            state[i] ^= keys[rnd][i]
        if rnd != 0:
            m9, m11, m13, m14 = (_MUL[i] for i in (9, 11, 13, 14))
            for col in range(0, 16, 4):
                a, b, c, d = state[col:col + 4]
                state[col:col + 4] = [
                    m14[a] ^ m11[b] ^ m13[c] ^ m9[d],
                    m9[a] ^ m14[b] ^ m11[c] ^ m13[d],
                    m13[a] ^ m9[b] ^ m14[c] ^ m11[d],
                    m11[a] ^ m13[b] ^ m9[c] ^ m14[d],
                ]
    return bytes(state)


def _pure_cbc_decrypt(body):
    if len(body) % 16:
        return b''
    result = bytearray()
    previous = _IMG_IV
    for off in range(0, len(body), 16):
        cipherblock = body[off:off + 16]
        plain = _aes_decrypt_block(cipherblock)
        result.extend(a ^ b for a, b in zip(plain, previous))
        previous = cipherblock
    return bytes(result)


def _image_kind(data):
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'GIF8'):
        return 'image/gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return ''


def _decode_image(data):
    if _image_kind(data):
        return data
    if not data or len(data) % 16:
        return b''
    try:
        try:
            from Crypto.Cipher import AES
            result = AES.new(_IMG_KEY, AES.MODE_CBC, _IMG_IV).decrypt(data)
        except ImportError:
            try:
                from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
                ctx = Cipher(algorithms.AES(_IMG_KEY), modes.CBC(_IMG_IV)).decryptor()
                result = ctx.update(data) + ctx.finalize()
            except ImportError:
                result = _pure_cbc_decrypt(data)
    except (ValueError, TypeError):
        return b''
    pad = result[-1]
    if 1 <= pad <= 16 and result[-pad:] == bytes([pad]) * pad:
        result = result[:-pad]
    if result.startswith(b'\xff\xd8\xff'):
        eoi = result.rfind(b'\xff\xd9')
        if eoi >= 0:
            result = result[:eoi + 2]
    return result if _image_kind(result) else b''


class _CatalogHTMLParser(HTMLParser):
    """Extract only cards inside the selected public catalog grid/template."""
    VOID = frozenset(('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'))

    def __init__(self, panel, original=False):
        super().__init__(convert_charrefs=True)
        self.panel = panel
        self.original = original
        self.stack = []
        self.groups = []
        self.group = None
        self.card = None
        self.totals = {}
        self.page = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get('class') or '').split())
        frame = {'tag': tag, 'group': False, 'card': False, 'episode': False, 'badge': False}
        if 'hg-channel-page' in classes:
            self.page = a.get('data-page')
        if tag == 'div' and 'hg-card-grid' in classes:
            key = a.get('data-channel-panel')
            if key and str(a.get('data-panel-total','')).isdigit():
                self.totals[key] = int(a['data-panel-total'])
            if self.group is None and ((self.original and 'is-active' in classes) or
                                       (not self.original and (self.panel is None or key == self.panel))):
                self.group = {'kind': 'grid', 'key': key, 'rows': []}
                frame['group'] = True
        if tag == 'template' and self.group is None and not self.original and a.get('data-panel-cards') == self.panel:
            self.group = {'kind': 'template', 'key': self.panel, 'rows': []}
            frame['group'] = True
        if self.group is not None and self.card is None and 'hg-drama-card' in classes:
            self.card = {'id': a.get('data-track-item-id') or a.get('data-track-id'),
                         'title': a.get('data-track-item-name') or a.get('data-track-title') or '',
                         'cover': '', '_episode': [], '_badge': []}
            frame['card'] = True
        if self.card is not None:
            frame['title'] = 'hg-drama-card__title' in classes
            if tag == 'a' and ('hg-drama-card__cover-link' in classes or frame['title']):
                m = re.search(r'/video/(\d+)', a.get('href') or '')
                if m:
                    self.card['id'] = m.group(1)
            if tag == 'img' and not self.card['cover']:
                for key in ('data-src', 'data-original', 'data-lazy-src', 'src'):
                    value = a.get(key) or ''
                    if value.startswith(('https://','//')):
                        self.card['cover'] = 'https:' + value if value.startswith('//') else value
                        break
                if not self.card['title']:
                    self.card['title'] = a.get('alt') or ''
            frame['episode'] = 'hg-drama-card__episode' in classes
            frame['badge'] = 'hg-drama-card__badges' in classes
        if tag not in self.VOID:
            self.stack.append(frame)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.card is not None:
            if not self.card['title'] and any(f.get('title') for f in self.stack):
                self.card['title'] = data.strip()
            if any(f['episode'] for f in self.stack):
                self.card['_episode'].append(data)
            if any(f['badge'] for f in self.stack):
                self.card['_badge'].append(data)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i]['tag'] != tag:
                continue
            frames = self.stack[i:]
            del self.stack[i:]
            for frame in reversed(frames):
                if frame['card'] and self.card is not None:
                    row = self.card
                    self.card = None
                    ep = ''.join(row.pop('_episode'))
                    badge = ''.join(row.pop('_badge'))
                    m = re.search(r'(\d+)\s*[集话話]',ep)
                    if m:
                        row['episode_count'] = int(m.group(1))
                    if any(x in badge for x in ('原创','原創')) or self.original:
                        row['is_original'] = True
                    if any(x in badge for x in ('完结','完結')):
                        row['is_finished'] = True
                    if str(row['id'] or '').isdigit() and self.group is not None:
                        self.group['rows'].append(row)
                if frame['group'] and self.group is not None:
                    self.groups.append(self.group)
                    self.group = None
            break

    def result(self):
        group = next((g for g in self.groups if g['kind']=='grid' and g['rows']), None)
        if group is None:
            group = next((g for g in self.groups if g['kind']=='template' and g['rows']), None)
        if group is None:
            return [], None
        rows = []
        seen = set()
        for row in group['rows']:
            key = str(row['id'])
            if key not in seen:
                seen.add(key)
                rows.append(row)
        return rows, self.totals.get(group['key'])


class Spider(BaseSpider):
    SITE = 'https://huangguoai.com'
    UA = ('Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36')

    CATEGORIES = (
        ('全部作品', 'all'),
        ('AI 成人短劇', '24'),
        ('AI 成人漫劇', '25'),
        ('熱播榜', 'rank:hot'),
        ('推薦榜', 'rank:recommend'),
        ('潛力榜', 'rank:potential'),
    )
    CATEGORY_ROUTES = {
        '24': 'ai-duanju',
        '25': 'ai-manju',
        '26': 'ai-huanlian',
        '27': 'ai-mogai',
    }
    VERSION = '2027-01-02-v19-android-home'
    HOME_WAIT = 12.0
    FILTER_CACHE_SECONDS = 180
    CATALOG_SCAN_SIZE = 50
    CATALOG_CACHE_LIMIT = 8
    CATALOG_CACHE_SECONDS = 600
    CATALOG_WORKERS = 3
    _HLS_TAG_URI = re.compile(r'(URI\s*=\s*)(["\'])(.*?)(\2)', re.I)

    def getName(self):
        return '黃果短劇（官方同步版 v2）'

    def init(self, extend=''):
        opts = self._parse_extend(extend)
        mode = str(opts.get('proxy_mode', 'auto')).lower()
        if mode not in ('auto', 'android', 'self'):
            mode = 'auto'
        if mode == 'auto':
            mode = ('android' if (sys.platform.startswith('android') or
                    hasattr(sys, 'getandroidapilevel') or
                    (sys.platform.startswith('linux') and
                     any(os.environ.get(k) for k in ('ANDROID_ROOT', 'ANDROID_ARGUMENT'))))
                    else 'self')
        self._proxy_mode = mode

        cmode = str(opts.get('cover_mode', 'auto')).lower()
        if cmode not in ('auto', 'base64', 'file', 'proxy', 'direct'):
            cmode = 'auto'
        if cmode == 'auto':
            cmode = 'proxy' if mode == 'android' else 'base64'
        self._cover_mode = cmode
        self._debug_cover = bool(opts.get('debug_cover', False))

        self._last_error = ''
        self._cdn_headers = {}
        self.headers = {'User-Agent': self.UA, 'Accept': 'application/json',
                        'Referer': self.SITE + '/'}
        self.session = requests.Session()
        retry_options = dict(total=2, backoff_factor=.4, status_forcelist=[429, 500, 502, 503, 504])
        methods = frozenset(('GET', 'POST'))
        try:
            retry = Retry(allowed_methods=methods, **retry_options)
        except TypeError:  # Older Android bundles with urllib3 < 1.26
            retry = Retry(method_whitelist=methods, **retry_options)
        self.session.mount('https://', HTTPAdapter(max_retries=retry))
        self.session.mount('http://', HTTPAdapter(max_retries=retry))
        self._img_cache = {}
        self._lock = threading.RLock()
        self._home_job = None
        self._home_at = 0
        # Don't retry slow catalog reads inside the Android client's 30 s task.
        self._index_session = requests.Session() if mode == 'android' else self.session
        self._cover_diagnostics = Counter()
        self._tag_cache = {}
        self._catalog_lock = threading.RLock()
        self._catalog_cache = {}
        self._catalog_diagnostics = {}
        self._category_route_modes = {}
        self._site_sort_cache = None
        self._site_sort_lock = threading.RLock()
        self._catalog_requests = {}
        self._html_catalog_modes = {}
        self._catalog_debug = self._flag(opts.get('catalog_debug')) is True
        if cmode == 'file':
            self._tmp_dir = os.path.join(tempfile.gettempdir(), 'hg_covers')

    @staticmethod
    def _parse_extend(extend):
        """兼容 dict、JSON 字串與 Base64 編碼 JSON 的篩選/設定參數"""
        if not extend:
            return {}
        if isinstance(extend, dict):
            return extend
        if isinstance(extend, str):
            s = extend.strip()
            if not s:
                return {}
            if s.startswith('{'):
                try:
                    obj = json.loads(s)
                    return obj if isinstance(obj, dict) else {}
                except (ValueError, TypeError):
                    return {}
            try:
                padded = s + '=' * (-len(s) % 4)
                decoded = base64.b64decode(padded).decode('utf-8', errors='ignore').strip()
                if decoded.startswith('{'):
                    obj = json.loads(decoded)
                    return obj if isinstance(obj, dict) else {}
            except Exception:
                pass
        return {}

    def _ready(self):
        if not hasattr(self, 'session'):
            self.init('')

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(?:m3u8|mp4)(?:\?|$)', str(url or ''), re.I))

    def manualVideoCheck(self):
        return False

    def _local_server_url(self):
        self._ready()
        with self._lock:
            if getattr(self, '_http_server', None):
                return 'http://127.0.0.1:%d' % self._http_server.server_address[1]
            if getattr(self, '_http_server_failed', False):
                return ''
            owner = self
            token = secrets.token_urlsafe(24)

            class Handler(BaseHTTPRequestHandler):
                protocol_version = 'HTTP/1.1'

                def log_message(self, format, *args):
                    pass

                def do_HEAD(self):
                    self._serve(True)

                def do_GET(self):
                    self._serve(False)

                def _serve(self, head_only):
                    path = urlsplit(self.path)
                    if path.path != '/hg':
                        self.send_error(404)
                        return
                    p = parse_qs(path.query, keep_blank_values=True)
                    if p.get('token', [''])[0] != token:
                        self.send_error(403)
                        return
                    action = p.get('hg_action', [''])[0]
                    upstream = p.get('hg_url', [''])[0]
                    code, content_type, payload, extra = owner._proxy_fetch(
                        action, upstream, range_header=self.headers.get('Range', ''))
                    self.send_response(code)
                    self.send_header('Content-Type', content_type)
                    self.send_header('Cache-Control', 'no-store' if action != 'image' else 'private, max-age=300')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    for key, val in extra.items():
                        self.send_header(key, val)
                    self.send_header('Content-Length', str(len(payload)))
                    self.end_headers()
                    if not head_only:
                        try:
                            self.wfile.write(payload)
                        except (BrokenPipeError, ConnectionResetError):
                            pass

            try:
                server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
                server.daemon_threads = True
                thread = threading.Thread(target=server.serve_forever, name='hg-loopback', daemon=True)
                thread.start()
                self._http_server = server
                self._server_token = token
                return 'http://127.0.0.1:%d' % server.server_address[1]
            except (OSError, RuntimeError):
                self._http_server_failed = True
                return ''

    def _proxy_base(self):
        return self._local_server_url()

    def _native_proxy_url(self, action, upstream):
        try:
            native = str(self.getProxyUrl() or '').strip()
        except Exception:
            native = ''
        if not native.startswith(('http://127.0.0.1:', 'http://localhost:')):
            return ''
        return native + ('&' if '?' in native else '?') + urlencode({
            'hg_action': action, 'hg_url': upstream})

    def _proxy_url(self, action, upstream):
        if getattr(self, '_proxy_mode', 'self') == 'android':
            native = self._native_proxy_url(action, upstream)
            if native:
                return native
        base = self._local_server_url()
        if base:
            return base + '/hg?' + urlencode({
                'token': self._server_token, 'hg_action': action, 'hg_url': upstream})
        return ''

    def _download_and_decode_image(self, url):
        with self._lock:
            cached = self._img_cache.get(url)
        if cached:
            self._cover_event('cache_hit')
            return cached, 'cache_ok'

        request_url = url
        headers = {'User-Agent': self.UA, 'Accept': '*/*', 'Referer': self.SITE + '/'}
        try:
            for _ in range(4):
                resp = requests.get(url, headers=headers, allow_redirects=False, timeout=10)
                if resp.status_code not in (301, 302, 303, 307, 308):
                    break
                target = urljoin(url, resp.headers.get('Location') or '')
                if target == url or not self._valid_url(target, image=True):
                    return b'', 'bad_redirect'
                url = target
            else:
                return b'', 'too_many_redirects'

            if resp.status_code != 200:
                return b'', f'http_{resp.status_code}'
            body = resp.content
            if not body:
                return b'', 'empty_body'
            if len(body) > 6 * 1024 * 1024:
                self._cover_event('cover_too_large')
                return b'', 'too_large'

            decoded = _decode_image(body)
            if not decoded:
                self._cover_event('decode_failed')
                return b'', f'decode_fail_len{len(body)}'

            with self._lock:
                if len(self._img_cache) >= 300:
                    self._img_cache.pop(next(iter(self._img_cache)))
                self._img_cache[request_url] = decoded
            self._cover_event('decode_ok')
            return decoded, 'ok'
        except requests.Timeout:
            self._cover_event('upstream_error')
            return b'', 'timeout'
        except (requests.RequestException, ValueError, TypeError) as exc:
            self._cover_event('upstream_error')
            return b'', f'err_{type(exc).__name__}'

    def _format_decoded_cover(self, url, decoded):
        mime = _image_kind(decoded) or 'image/jpeg'
        ext = {'image/jpeg': '.jpg', 'image/png': '.png',
               'image/gif': '.gif', 'image/webp': '.webp'}.get(mime, '.jpg')
        if getattr(self, '_cover_mode', 'base64') == 'file':
            try:
                os.makedirs(self._tmp_dir, exist_ok=True)
                digest = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
                fpath = os.path.join(self._tmp_dir, digest + ext)
                if not os.path.exists(fpath):
                    with open(fpath, 'wb') as f:
                        f.write(decoded)
                return 'file://' + fpath, 'file_ok'
            except OSError:
                return '', 'file_write_err'
        b64 = base64.b64encode(decoded).decode('ascii')
        return f'data:{mime};base64,{b64}', 'b64_ok'

    def _convert_single_cover(self, url):
        if not url or not str(url).startswith('https://'):
            return url, 'non_https'
        if not self._valid_url(url, image=True):
            return url, 'allowlist_skip'
        decoded, tag = self._download_and_decode_image(url)
        if not decoded:
            return '', tag
        return self._format_decoded_cover(url, decoded)

    def _batch_convert_pics(self, items):
        cmode = getattr(self, '_cover_mode', 'base64')
        if not items or cmode not in ('base64', 'file'):
            return items

        def worker(item):
            raw_url = item.get('vod_pic', '')
            host = urlparse(raw_url).hostname or 'no-host'
            new_pic, status = self._convert_single_cover(raw_url)
            item['vod_pic'] = new_pic
            if getattr(self, '_debug_cover', False):
                rem = item.get('vod_remarks', '')
                item['vod_remarks'] = f'[{status}|{host}] {rem}'.strip()

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(worker, item) for item in items if item.get('vod_pic')]
            for future in futures:
                try:
                    future.result(timeout=12)
                except Exception:
                    pass
        return items

    def _proxy_fetch(self, action, url, range_header=''):
        if action not in ('image', 'hls', 'asset'):
            return 400, 'text/plain', b'unknown action', {}
        if not self._valid_url(url, image=(action == 'image')):
            return 403, 'text/plain', b'blocked URL', {}
        if action == 'image':
            decoded, _ = self._download_and_decode_image(url)
            if not decoded:
                return 502, 'text/plain', b'image decrypt failed', {}
            return 200, _image_kind(decoded), decoded, {}
        headers = {'User-Agent': self.UA, 'Accept': '*/*', 'Referer': self.SITE + '/'}
        headers.update(getattr(self, '_cdn_headers', {}))
        if range_header and action == 'asset' and re.fullmatch(r'bytes=\d+-\d*', range_header):
            headers['Range'] = range_header
        try:
            for _ in range(4):
                resp = requests.get(url, headers=headers, allow_redirects=False, timeout=20)
                if resp.status_code not in (301, 302, 303, 307, 308):
                    break
                target = urljoin(url, resp.headers.get('Location') or '')
                if target == url or not self._valid_url(target, image=False):
                    return 502, 'text/plain', b'invalid redirect', {}
                url = target
            else:
                return 502, 'text/plain', b'too many redirects', {}
            resp.raise_for_status()
            body = resp.content
            if action == 'hls':
                if not body.lstrip().startswith(b'#EXTM3U'):
                    return 502, 'text/plain', b'not a HLS playlist', {}
                return (200, 'application/vnd.apple.mpegurl',
                        self._rewrite_hls(body, url, self._proxy_url), {})
            content_type = resp.headers.get('Content-Type', 'application/octet-stream').split(';')[0]
            extra = {}
            if resp.status_code == 206:
                for field in ('Content-Range', 'Accept-Ranges'):
                    if resp.headers.get(field):
                        extra[field] = resp.headers[field]
            return resp.status_code, content_type, body, extra
        except (requests.RequestException, ValueError, TypeError):
            return 502, 'text/plain', b'upstream request failed', {}

    @staticmethod
    def _valid_url(url, image=False):
        try:
            p = urlparse(url)
            host = (p.hostname or '').lower()
            if p.scheme != 'https' or p.username or p.password or not host:
                return False
            if p.port not in (None, 443):
                return False
            if image:
                return (host.startswith('pic.')
                        or host in ('new.drleao.cn', 'new2.drleao.cn', 'image.drleao.cn')
                        or host.endswith('.elcvgx.com')
                        or host.endswith('.qnlycc.cn')
                        or host.endswith('.drleao.cn'))
            return (host in ('yd-hls.hzjvlo.cn', 'yd-lphu-hls.hzjvlo.cn',
                             'tp3.drleao.cn') or host.endswith('.hzjvlo.cn')
                    or host.endswith('.drleao.cn') or host.endswith('.elcvgx.com'))
        except ValueError:
            return False

    def _api_call(self, method, path, data=None):
        self._ready()
        if not path.startswith('/api/') or '://' in path or path.startswith('//'):
            return {}
        method = method.upper()
        if method not in ('GET', 'POST'):
            return {}
        payload = (json.dumps(data if data is not None else {}, ensure_ascii=False,
                              separators=(',', ':')).encode('utf-8') if method == 'POST'
                   else b'')
        envelope = {'method': method, 'path': path,
                    'body': base64.b64encode(payload).decode('ascii') if payload else '',
                    'content_type': 'application/json' if method == 'POST' else ''}
        errors = []
        catalog = method == 'GET' and path.startswith(('/api/videos?', '/api/site/sorts/', '/api/videos/category/'))
        session = self._index_session if catalog else self.session
        timeout = (1.5, 2) if session is not self.session else 16
        for edge in (True, False):
            try:
                headers = dict(self.headers)
                if not edge and method == 'POST':
                    headers.update({'Content-Type': 'application/json', 'Origin': self.SITE})
                if edge:
                    response = session.post(self.SITE + '/api/edge/request',
                                            json=envelope, headers=headers, timeout=timeout)
                elif method == 'GET':
                    response = session.get(self.SITE + path, headers=headers, timeout=timeout)
                else:
                    response = self.session.post(self.SITE + path, data=payload,
                                                 headers=headers, timeout=16)
                response.raise_for_status()
                obj = response.json()
                if not isinstance(obj, dict):
                    continue
                if str(obj.get('status', '1')) == '0':
                    errors.append(str(obj.get('msg') or 'upstream API status 0'))
                    continue
                data_obj = obj.get('data', obj)
                if session is not self.session and edge and path == self._videos_query_path('all', 1):
                    rows = (data_obj.get('items') or data_obj.get('list')
                            if isinstance(data_obj, dict) else data_obj)
                    if not isinstance(rows, list) or not rows:
                        errors.append('empty edge catalog')
                        continue
                if isinstance(data_obj, dict) and data_obj:
                    self._last_error = ''
                    return data_obj
                if isinstance(data_obj, list):
                    self._last_error = ''
                    return {'items': data_obj}
            except requests.HTTPError as exc:
                errors.append('HTTP %s' % getattr(exc.response, 'status_code', '?'))
            except (requests.RequestException, ValueError, TypeError) as exc:
                errors.append(type(exc).__name__)
        self._last_error = '/'.join(errors)[:120] or 'API returned no data'
        return {}

    def _get_json(self, path):
        return self._api_call('GET', path)

    def _post_json(self, path, data=None):
        return self._api_call('POST', path, data)

    @staticmethod
    def _public_media_url(url):
        try:
            p = urlparse(url)
            host = (p.hostname or '').lower()
            if p.scheme != 'https' or not host or p.username or p.password or p.port not in (None, 443):
                return False
            if host in ('localhost', 'localhost.localdomain') or host.endswith('.local'):
                return False
            import ipaddress
            try:
                return ipaddress.ip_address(host).is_global
            except ValueError:
                return '.' in host and not host.endswith('.')
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _play_url_from(data):
        if not isinstance(data, dict):
            return '', {}
        headers = {}
        cdn = data.get('cdn')
        if isinstance(cdn, dict):
            name, value = cdn.get('authKey'), cdn.get('authValue')
            if (isinstance(name, str) and isinstance(value, str) and
                    re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,63}', name) and
                    name.lower() not in ('host', 'cookie', 'authorization',
                                         'connection', 'transfer-encoding',
                                         'content-length', 'referer', 'origin')):
                headers[name] = value
        candidates = [data.get('video_url'), data.get('url'), data.get('play_url')]
        streams = data.get('streams')
        if isinstance(streams, dict):
            candidates.extend(streams.get(key) for key in ('main', 'avc', 'hevc', 'preview'))
        if isinstance(data.get('videos'), list):
            candidates.extend(x.get('url') if isinstance(x, dict) else x
                              for x in data['videos'])
        candidates.append(data.get('video_url_hevc'))
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.startswith('https://'):
                return candidate, headers
        return '', headers

    def homeContent(self, filter=False):
        self._ready()
        if self._proxy_mode == 'android':
            # Android calls homeContent and homeVideoContent sequentially. Share
            # a single page and never wait on optional category scans at startup.
            data = self._android_home(for_tags=True)
            rows = data.get('items') or data.get('list') or []
            tag_options = {}
            for slug in ('all', '24', '25'):
                tags = Counter(tag for row in rows if isinstance(row, dict)
                               and self._match_category(row, slug) for tag in self._clean_tags(row))
                tag_options[slug] = [tag for tag, _ in tags.most_common()]
        else:
            tag_options = self._tag_filter_options()
        sort_vals = [
            {'n': '最近更新', 'v': 'latest'},
            {'n': '當前最熱', 'v': 'hot'},
            {'n': '黃果原創', 'v': 'original'},
        ]
        status_vals = [
            {'n': '全部狀態', 'v': 'all'},
            {'n': '已完結', 'v': 'finished'},
            {'n': '連載中', 'v': 'ongoing'},
        ]
        filters = {}
        for _, slug in self.CATEGORIES:
            if slug.startswith('rank:'):
                filters[slug] = []
                continue
            tags = tag_options.get(slug) or []
            tag_vals = [{'n': '全部題材', 'v': 'all'}] + [{'n': t, 'v': t} for t in tags]
            filters[slug] = [
                {'key': 'sort', 'name': '排序', 'value': sort_vals},
                {'key': 'tag', 'name': '題材', 'value': tag_vals},
                {'key': 'status', 'name': '狀態', 'value': status_vals},
            ]
        return {
            'class': [{'type_id': slug, 'type_name': name}
                      for name, slug in self.CATEGORIES],
            'filters': filters,
        }

    @staticmethod
    def _clean_tags(item):
        raw = item.get('tags') if isinstance(item, dict) else None
        if not isinstance(raw, (list, tuple)):
            return []
        found = []
        for value in raw:
            if isinstance(value, dict):
                value = value.get('name') or value.get('title')
            if not isinstance(value, str):
                continue
            tag = value.strip()
            if not tag or len(tag) > 36 or any(ord(ch) < 32 for ch in tag):
                continue
            if tag not in found:
                found.append(tag)
        return found

    def _tag_filter_options(self):
        self._ready()
        now = time.monotonic()
        with self._lock:
            saved = self._tag_cache.get('options')
            if saved and now - saved['at'] < self.FILTER_CACHE_SECONDS:
                return {k: list(v) for k, v in saved['values'].items()}

        counts = {}
        all_tags = Counter()
        slugs = [slug for _, slug in self.CATEGORIES if not slug.startswith('rank:')]

        def fetch_slug_tags(slug):
            data = self._catalog_page(slug, 1, size=self.CATALOG_SCAN_SIZE)
            entries = data.get('items') if isinstance(data, dict) else None
            count = Counter()
            for item in (entries if isinstance(entries, list) else []):
                count.update(self._clean_tags(item))
            return slug, count

        with ThreadPoolExecutor(max_workers=3) as pool:
            for slug, count in pool.map(fetch_slug_tags, slugs):
                counts[slug] = count
                all_tags.update(count)
        counts['all'] = all_tags

        options = {}
        for _, slug in self.CATEGORIES:
            if slug.startswith('rank:'):
                continue
            count = counts.get(slug, Counter())
            observed = sorted(count, key=lambda tag: (-count[tag], tag))
            options[slug] = observed or list((saved or {}).get('values', {}).get(slug, []))
        with self._lock:
            self._tag_cache['options'] = {'at': time.monotonic(), 'values': options}
        return options

    @staticmethod
    def _flag(value):
        if isinstance(value, bool):
            return value
        if value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            value = value.strip().lower()
            if value in ('1', 'true', 'yes'):
                return True
            if value in ('0', 'false', 'no'):
                return False
        return None

    @staticmethod
    def _match_category(item, tid):
        if tid == 'all':
            return True
        cid = item.get('cate_id')
        if cid is None and isinstance(item.get('category'), dict):
            cid = item['category'].get('id')
        # The category-scoped list is authoritative when the card omits its ID.
        return cid is None or str(cid) == str(tid)

    @staticmethod
    def _videos_query_path(tid, page, sort='latest', size=20):
        q = {'page': page, 'size': size}
        if tid != 'all':
            q['cate_id'] = tid
        if sort == 'hot':
            q['sort'] = 'hot_window'
        elif sort == 'original':
            q['sort'] = 'hot_window'
            q['is_original'] = 1
        return '/api/videos?' + urlencode(q)

    def _site_sort_routes(self):
        # Follow HGhub's ChannelPage: retrieve the site's actual route strings
        # rather than equating our display labels with upstream query values.
        self._ready()
        with self._site_sort_lock:
            now = time.monotonic()
            cached = self._site_sort_cache
            if cached and now - cached['at'] < self.CATALOG_CACHE_SECONDS:
                return dict(cached['routes'])
            data = self._get_json('/api/site/sorts/video')
            rows = data.get('items', data.get('list', [])) if isinstance(data, dict) else []
            routes = {}
            for item in rows if isinstance(rows, list) else []:
                if not isinstance(item, dict):
                    continue
                route = str(item.get('route') or '').strip()
                name = str(item.get('name') or item.get('title') or '').strip()
                if not route or route == 'watchings' or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', route):
                    continue
                label = name + ' ' + route.lower()
                if any(x in label for x in ('原创', '原創', 'original')):
                    key = 'original'
                elif any(x in label for x in ('最热', '最熱', '热播', '熱播', 'hot')):
                    key = 'hot'
                elif any(x in label for x in ('最近更新', '最新', 'latest', 'recent')):
                    key = 'latest'
                else:
                    continue
                routes.setdefault(key, route)
            self._site_sort_cache = {'at': now, 'routes': routes}
            return dict(routes)

    def _record_catalog_request(self, tid, sort, page, size, path, data, mode, error=''):
        rows = data.get('items', data.get('list', [])) if isinstance(data, dict) else []
        ids = []
        timestamps = []
        for item in rows[:10] if isinstance(rows, list) else []:
            if isinstance(item, dict):
                value = item.get('id', item.get('video_id'))
                if value is not None:
                    ids.append(str(value))
                    timestamps.append({'id': str(value), **{k: item[k] for k in
                        ('created_at', 'updated_at', 'publish_time', 'last_update_time', 'is_original')
                        if k in item and isinstance(item[k], (str, int, float, bool))}})
        entry = {'category': tid, 'sort': sort, 'page': page, 'size': size,
                 'path': path, 'mode': mode, 'first_ids': ids, 'first_items': timestamps,
                 'count': len(rows) if isinstance(rows, list) else 0, 'error': error}
        with self._lock:
            key = (tid, sort, size, page)
            if len(self._catalog_requests) >= 40 and key not in self._catalog_requests:
                self._catalog_requests.pop(next(iter(self._catalog_requests)))
            self._catalog_requests[key] = entry
        if self._catalog_debug:
            print('HG catalog ' + json.dumps(entry, ensure_ascii=False))
        return data

    def _catalog_page(self, tid, page, sort='latest', size=20):
        self._ready()
        route = self.CATEGORY_ROUTES.get(tid)
        key = (tid, sort, size)
        legacy = self._videos_query_path(tid, page, sort, size=size)
        # Restore the v14 native list contract for hot/original. The live
        # v16 report shows the site-sort route on the channel endpoint fails
        # for these modes. Never reuse a channel route for either mode.
        if not route or sort in ('hot', 'original'):
            data = self._get_json(legacy)
            with self._lock:
                self._category_route_modes[key] = ('legacy', time.monotonic(), '')
            return self._record_catalog_request(tid, sort, page, size, legacy, data, 'videos',
                                                self._last_error if not data else '')
        now = time.monotonic()
        with self._lock:
            saved = self._category_route_modes.get(key)
        # Freeze the endpoint AND explicit sort for an active pagination sequence.
        # Re-evaluate at a fresh first page only after the cache has expired.
        if saved and (page != 1 or now - saved[1] < self.CATALOG_CACHE_SECONDS):
            mode, _, sort_route = saved
        else:
            sort_route = self._site_sort_routes().get(sort, '')
            mode = 'route' if sort_route or sort == 'latest' else 'legacy'
        if mode == 'legacy':
            data = self._get_json(legacy)
            with self._lock:
                self._category_route_modes[key] = ('legacy', now, '')
            return self._record_catalog_request(tid, sort, page, size, legacy, data, 'videos',
                                                self._last_error if not data else '')
        query = {'page': page, 'size': size}
        if sort_route:
            query['sort'] = sort_route
        path = '/api/videos/category/' + route + '?' + urlencode(query)
        data = self._get_json(path)
        if isinstance(data, dict) and isinstance(data.get('items', data.get('list')), list):
            with self._lock:
                self._category_route_modes[key] = ('route', now, sort_route)
            return self._record_catalog_request(tid, sort, page, size, path, data, 'category-route')
        # An explicit route must not silently change to a different catalog.
        # Keep failures observable and allow retry without mixing page orders.
        error = self._last_error or 'invalid category response'
        self._record_catalog_request(tid, sort, page, size, path, data, 'category-route', error)
        return {}

    def _catalog_matches(self, item, tid, sort, tag, status):
        if not self._match_category(item, tid):
            return False
        if sort == 'original' and self._flag(item.get('is_original')) is not True:
            return False
        if tag != 'all' and tag not in self._clean_tags(item):
            return False
        finished = self._flag(item.get('is_finished'))
        if status == 'finished' and finished is not True:
            return False
        if status == 'ongoing' and finished is not False:
            return False
        return True

    @staticmethod
    def _catalog_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _filtered_catalog(self, tid, page, sort, tag, status):
        # Keep the upstream ordering, filter BEFORE slicing into display pages,
        # and share raw pages across filter combinations with the same sort.
        self._ready()
        limit = 20
        key = (tid, sort)
        target = page * limit + 1
        with self._catalog_lock:
            now = time.monotonic()
            state = self._catalog_cache.get(key)
            if state is None or now - state['at'] >= self.CATALOG_CACHE_SECONDS:
                if key not in self._catalog_cache and len(self._catalog_cache) >= self.CATALOG_CACHE_LIMIT:
                    oldest = min(self._catalog_cache, key=lambda k: self._catalog_cache[k]['at'])
                    self._catalog_cache.pop(oldest, None)
                state = {'at': now, 'rows': [], 'seen': set(), 'next': 1,
                         'done': False, 'last_page': 0}
                self._catalog_cache[key] = state
            matched = [row for row in state['rows']
                       if self._catalog_matches(row, tid, sort, tag, status)]
            request_count = 0
            started = time.monotonic()
            while len(matched) < target and not state['done']:
                first = state['next']
                last = state['last_page']
                # Discover real pagination from the first response. Once known,
                # fetch at most three consecutive pages together, in source order.
                width = min(self.CATALOG_WORKERS, max(1, last - first + 1)) if last else 1
                pages = list(range(first, first + width))
                def load(number):
                    return self._catalog_page(tid, number, sort, size=self.CATALOG_SCAN_SIZE)
                if width == 1:
                    batch = [load(first)]
                else:
                    with ThreadPoolExecutor(max_workers=width) as pool:
                        batch = list(pool.map(load, pages))
                request_count += len(pages)
                for upstream_page, data in zip(pages, batch):
                    if not isinstance(data, dict) or not data:
                        # Do not mistake an upstream failure for the last page.
                        self._catalog_diagnostics = {'category': tid, 'sort': sort,
                            'tag': tag, 'status': status, 'page': page,
                            'upstream_page': upstream_page, 'error': 'upstream request failed'}
                        raise RuntimeError('Catalog request failed; retry the same page')
                    rows = data.get('items')
                    if rows is None:
                        rows = data.get('list')
                    if not isinstance(rows, list):
                        raise RuntimeError('Catalog response has no item list')
                    pagination = data.get('pagination') or {}
                    if not isinstance(pagination, dict):
                        pagination = {}
                    reported_pages = self._catalog_int(pagination.get('pages'))
                    reported_size = self._catalog_int(pagination.get('size'))
                    reported_total = self._catalog_int(pagination.get('total'), -1)
                    if reported_pages > 0:
                        state['last_page'] = reported_pages
                    elif reported_total >= 0 and reported_size > 0:
                        state['last_page'] = (reported_total + reported_size - 1) // reported_size
                    new_count = 0
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        raw_id = row.get('id') if row.get('id') is not None else row.get('video_id')
                        if raw_id is None or str(raw_id) in state['seen']:
                            continue
                        state['seen'].add(str(raw_id))
                        state['rows'].append(row)
                        new_count += 1
                        if self._catalog_matches(row, tid, sort, tag, status):
                            matched.append(row)
                    done = (not rows or
                            (reported_pages > 0 and upstream_page >= reported_pages) or
                            (reported_total >= 0 and reported_size > 0 and
                             upstream_page * reported_size >= reported_total))
                    if rows and not new_count and not done:
                        # Repeated pages must not create an infinite loop or a fake total.
                        raise RuntimeError('Catalog returned a duplicate upstream page')
                    state['next'] += 1
                    state['done'] = done
                    if done:
                        break
            count = len(matched)
            visible = matched[(page - 1) * limit:page * limit]
            self._catalog_diagnostics = {'category': tid, 'sort': sort,
                'tag': tag, 'status': status, 'page': page,
                'upstream_pages': state['next'] - 1, 'matches_seen': count,
                'total_exact': state['done'], 'requests': request_count,
                'scan_ms': int((time.monotonic() - started) * 1000),
                'endpoint': ('category-route' if self._category_route_modes.get(
                    (tid, sort, self.CATALOG_SCAN_SIZE), ('legacy', 0))[0] == 'route' else 'videos')}
            # Until the source is exhausted, total is a lower bound, but a next
            # display page is advertised only after finding its first match.
            result = {'items': visible, 'pagination': {'page': page,
                'pages': max(1, (count + limit - 1) // limit),
                'size': limit, 'total': count}}
        return self._list(result)

    def _cover_event(self, name):
        self._ready()
        with self._lock:
            self._cover_diagnostics[name] += 1

    def _cover_url(self, value):
        cmode = getattr(self, '_cover_mode', 'base64')
        if not isinstance(value, str) or not value:
            self._cover_event('missing_cover')
            return ''
        if cmode in ('base64', 'file', 'direct'):
            return value if value.startswith('https://') else ''
        if not self._valid_url(value, image=True):
            self._cover_event('not_in_image_allowlist')
            return value if value.startswith('https://') else ''
        proxy = self._proxy_url('image', value)
        self._cover_event('proxy_url_created' if proxy else 'proxy_url_missing')
        return proxy or ''

    def _video_item(self, item):
        raw_id = item.get('id') if item.get('id') is not None else item.get('video_id')
        n = self._catalog_int(item.get('episode_count'))
        badges = []
        rank = item.get('rank')
        if rank is not None and str(rank).isdigit() and int(rank) > 0:
            badges.append(f'#{int(rank)}')
        if self._flag(item.get('is_original')) is True:
            badges.append('原創')
        if self._flag(item.get('is_finished')) is True:
            badges.append('已完結')
        if n:
            badges.append('%d 集' % n)
        rem = ' · '.join(badges)
        return {
            'vod_id': str(raw_id),
            'vod_name': item.get('title') or '未命名',
            'vod_pic': self._cover_url(item.get('cover') or ''),
            'vod_remarks': rem,
            'vod_content': item.get('description') or '',
            'style': {'type': 'rect', 'ratio': 0.68},
        }

    def _list(self, data):
        if not isinstance(data, dict):
            data = {}
        p = data.get('pagination') if isinstance(data.get('pagination'), dict) else {}
        raw_rows = data.get('items') or data.get('list') or []
        items = [self._video_item(x) for x in raw_rows
                 if isinstance(x, dict) and (x.get('id') is not None or x.get('video_id') is not None)]
        self._batch_convert_pics(items)
        return {'list': items,
                'page': self._catalog_int(p.get('page') or 1, 1),
                'pagecount': self._catalog_int(p.get('pages') or 1, 1),
                'limit': self._catalog_int(p.get('size') or 20, 20),
                'total': self._catalog_int(p.get('total') or len(items), len(items))}

    def _newest_page(self, page):
        """Public, server-rendered latest releases. Keep its own page boundaries."""
        path = '/newest' if page == 1 else '/newest/%d/' % page
        response = self._index_session.get(self.SITE + path, headers={
            'User-Agent': self.UA, 'Accept': 'text/html', 'Referer': self.SITE + '/'
        }, timeout=(1.5, 3))
        response.raise_for_status()
        html = response.content.decode('utf-8', 'replace')
        parser = _CatalogHTMLParser(None)
        parser.feed(html)
        parser.close()
        rows, _ = parser.result()
        rows = [row for row in rows if row.get('title')]
        if not rows or (parser.page and str(parser.page) != str(page)):
            return {}
        pages = [int(n) for n in re.findall(r'''href=["'](?:https://huangguoai\.com)?/newest/(\d+)/?["']''', html)]
        last = max([page] + pages)
        total = re.search(r'共\s*([\d,]+)\s*部', html)
        count = self._catalog_int(total[1].replace(',', '')) if total else 0
        data = {'items': rows, 'pagination': {'page': page, 'pages': last,
                'size': len(rows), 'total': count or len(rows) * last}}
        return self._record_catalog_request('all', 'latest', page, 20, path, data, 'newest-html')

    def _load_android_home(self, job):
        data = {}
        try:
            data = self._catalog_page('all', 1)
            rows = data.get('items') or data.get('list') or []
            if not isinstance(rows, list) or not any(
                    isinstance(row, dict) and (row.get('id') is not None or row.get('video_id') is not None)
                    for row in rows):
                data = self._newest_page(1)
                source = 'newest'
            else:
                source = 'api'
            if data:
                with self._lock:
                    self._html_catalog_modes[('all', 'latest')] = source
        except Exception as exc:
            # The Android bridge discards both results if either callback raises.
            self._last_error = (self._last_error + '/' + type(exc).__name__).strip('/')[:120]
            data = {}
        job.set_result(data)

    def _android_home(self, for_tags=False):
        with self._lock:
            job = self._home_job
            if job is None or (job.done() and time.monotonic() - self._home_at > self.HOME_WAIT):
                self._home_at = time.monotonic()
                self._home_job = job = Future()
                try:
                    threading.Thread(target=self._load_android_home, args=(job,), daemon=True).start()
                except RuntimeError:
                    self._last_error = 'home worker unavailable'
                    job.set_result({})
            remaining = max(0, self.HOME_WAIT - (time.monotonic() - self._home_at))
        try:
            data = job.result(timeout=min(remaining, .75) if for_tags else remaining)
        except FutureTimeout:
            if not for_tags:
                self._last_error = 'home request timed out'
            return {}
        if not data and not for_tags:
            with self._lock:
                if self._home_job is job:
                    self._home_job = None
        return data

    def homeVideoContent(self):
        self._ready()
        if self._proxy_mode == 'android':
            return self._list(self._android_home())
        return self._list(self._get_json(self._videos_query_path('all', 1)))

    def _website_catalog(self, tid, page, sort):
        """One app page per official desktop page; never reorder cards locally."""
        self._ready()
        if sort == 'original':
            route = {'all': '/original/', '24': '/original/duanju/', '25': '/original/manju/'}.get(tid)
        elif tid in ('24','25') and sort in ('latest','hot'):
            route = '/' + self.CATEGORY_ROUTES[tid] + ('/hot/' if sort == 'hot' else '/')
        else:
            route = None
        if not route:
            return None
        path = route + (str(page) + '/' if page > 1 else '')
        headers = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
                   'Accept': 'text/html,application/xhtml+xml', 'Referer': self.SITE + '/'}
        timeout = (2, 3) if self._proxy_mode == 'android' else 12
        response = self._index_session.get(self.SITE + path, headers=headers, timeout=timeout)
        response.raise_for_status()
        parser = _CatalogHTMLParser(sort, sort == 'original')
        parser.feed(response.text)
        rows, total = parser.result()
        if not rows or total is None or total < len(rows) or any(not x['title'] or not x['cover'] for x in rows):
            raise ValueError('Incomplete website catalog metadata')
        if str(parser.page or '') != str(page):
            raise ValueError('Unexpected website catalog page')
        size = 39
        if len(rows) != min(size, total - (page-1)*size):
            raise ValueError('Unexpected website catalog page size')
        for row in rows:
            if tid != 'all':
                row['cate_id'] = tid
        data = {'items': rows, 'pagination': {'page': page, 'pages': max(1,(total+size-1)//size), 'size': size, 'total': total}}
        return self._record_catalog_request(tid,sort,page,20,path,data,'website-html')

    def categoryContent(self, tid, pg, filter=False, extend=None):
        self._ready()
        tid = str(tid)
        valid_tids = {slug for _, slug in self.CATEGORIES}
        if tid not in valid_tids:
            return self._list({})
        try:
            page = max(1, int(pg or 1))
        except (ValueError, TypeError):
            page = 1

        if tid.startswith('rank:'):
            rank_type = tid.split(':', 1)[1]
            if page > 1:
                return self._list({'items': [], 'pagination': {'page': page, 'pages': 1, 'size': 20, 'total': 0}})
            return self._list(self._get_json('/api/ranks/' + rank_type))

        ext = self._parse_extend(extend)
        sort_by = str(ext.get('sort') or 'latest').strip()
        tag_by = str(ext.get('tag') or 'all').strip()
        status_by = str(ext.get('status') or 'all').strip()

        if sort_by not in ('latest', 'hot', 'original'):
            sort_by = 'latest'
        if status_by not in ('finished', 'ongoing'):
            status_by = 'all'
        if not tag_by:
            tag_by = 'all'

        if tag_by != 'all' or status_by != 'all':
            return self._filtered_catalog(tid, page, sort_by, tag_by, status_by)

        # Native unfiltered listing: same ordering and pagination as upstream.
        self._catalog_diagnostics = {'category': tid, 'sort': sort_by,
            'tag': tag_by, 'status': status_by, 'page': page, 'native': True}
        key = (tid, sort_by)
        with self._lock:
            mode = self._html_catalog_modes.get(key)
        if self._proxy_mode == 'android' and key == ('all', 'latest'):
            if page == 1:
                return self._list(self._android_home())
            if mode == 'newest':
                return self._list(self._newest_page(page))
        data = None
        if page == 1 or mode == 'website':
            try:
                data = self._website_catalog(tid, page, sort_by)
            except (requests.RequestException, ValueError) as exc:
                if mode == 'website' and page > 1:
                    raise RuntimeError('Website catalog request failed; retry same page') from exc
                data = None
            with self._lock:
                self._html_catalog_modes[key] = 'website' if data is not None else 'api'
        if data is None:
            data = self._catalog_page(tid, page, sort_by)
        with self._lock:
            request = dict(self._catalog_requests.get((tid, sort_by, 20, page), {}))
        self._catalog_diagnostics['endpoint'] = request.get('mode', 'unknown')
        self._catalog_diagnostics['request'] = request
        if not data:
            raise RuntimeError('Catalog request failed: ' + (request.get('error') or 'empty API response'))
        return self._list(data)

    def searchContent(self, key, quick=False, pg='1'):
        if not str(key or '').strip():
            return self._list({})
        return self._list(self._get_json('/api/search?' + urlencode({
            'q': str(key).strip(), 'page': max(1, int(pg or 1)), 'size': 20})))

    def detailContent(self, array):
        vid = str(array[0]).strip() if array else ''
        if not vid.isdecimal():
            return {'list': []}
        item = self._get_json('/api/videos/' + vid)
        if not isinstance(item, dict) or not item:
            return {'list': []}
        eps = []
        for x in item.get('episodes') or []:
            if not isinstance(x, dict) or not str(x.get('ep_num', '')).isdigit():
                continue
            if str(x.get('status') or '').lower() in ('locked', 'disabled', 'unavailable') or x.get('status') == 0:
                continue
            eps.append(int(x['ep_num']))
        if not eps:
            eps = list(range(1, min(int(item.get('episode_count') or 0), 500) + 1))
        if not eps and item.get('video_url'):
            eps = [1]
        one = '#'.join('第%d集$%s:%d' % (ep, vid, ep) for ep in sorted(set(eps)))
        can_proxy = bool(self._proxy_url('hls', 'https://yd-hls.hzjvlo.cn/test.m3u8'))
        detail = self._video_item(item)
        detail.update({
            'vod_year': str(item.get('created_at') or '')[:4],
            'vod_actor': (item.get('author') or {}).get('name', '')
                if isinstance(item.get('author'), dict) else '',
            'vod_tag': ','.join(self._clean_tags(item)),
            'vod_play_from': '黃果直連' + ('$$$黃果代理' if can_proxy else ''),
            'vod_play_url': one + ('$$$' + one if can_proxy else ''),
        })
        items = [detail]
        self._batch_convert_pics(items)
        return {'list': items}

    def playerContent(self, flag, pid, vipFlags=None):
        value = str(pid or '')
        if not re.fullmatch(r'[0-9]+:[0-9]+', value):
            return {'parse': 0, 'jx': 0, 'url': ''}
        vid, ep = value.split(':', 1)
        paths = (
            ('POST', '/api/videos/%s/episodes/%s/playback' % (vid, ep)),
            ('GET', '/api/videos/%s/play?%s' % (
                vid, urlencode({'ep': ep, 'page_texts': 0}))),
            ('POST', '/api/videos/%s/playback' % vid),
        )
        url = ''
        extra = {}
        for method, path in paths:
            data = self._post_json(path, {}) if method == 'POST' else self._get_json(path)
            url, extra = self._play_url_from(data)
            if url and self._public_media_url(url):
                break
            url = ''
        if not url:
            return {'parse': 0, 'jx': 0, 'url': ''}
        self._cdn_headers = extra
        use_proxy = '代理' in str(flag or '')
        if use_proxy and self._valid_url(url):
            proxied = self._proxy_url('hls' if '.m3u8' in urlparse(url).path.lower() else 'asset', url)
            if proxied:
                return {'parse': 0, 'jx': 0, 'url': proxied,
                        'header': {'User-Agent': self.UA}}
        return {'parse': 0, 'jx': 0, 'url': url,
                'header': dict({'User-Agent': self.UA, 'Referer': self.SITE + '/'}, **extra)}

    @classmethod
    def _rewrite_hls(cls, data, origin, proxify):
        lines = []
        for line in data.decode('utf-8-sig', errors='replace').splitlines():
            stripped = line.strip()
            if not stripped:
                lines.append(line)
                continue
            if stripped.startswith('#'):
                def replace(match):
                    if not match.group(3).strip():
                        return match.group(0)
                    candidate = urljoin(origin, match.group(3))
                    if not cls._valid_url(candidate):
                        return match.group(0)
                    kind = 'hls' if '.m3u8' in urlparse(candidate).path.lower() else 'asset'
                    new_url = proxify(kind, candidate)
                    return match.group(1) + match.group(2) + (new_url or candidate) + match.group(4)
                lines.append(cls._HLS_TAG_URI.sub(replace, line))
            else:
                candidate = urljoin(origin, stripped)
                if cls._valid_url(candidate):
                    kind = 'hls' if '.m3u8' in urlparse(candidate).path.lower() else 'asset'
                    lines.append(proxify(kind, candidate) or candidate)
                else:
                    lines.append(line)
        return ('\n'.join(lines) + '\n').encode('utf-8')

    def proxy(self, params):
        return self.localProxy(params)

    def localProxy(self, params):
        params = params or {}
        action = str(params.get('hg_action') or '')
        url = str(params.get('hg_url') or '')
        code, content_type, body, headers = self._proxy_fetch(action, url,
            range_header=str(params.get('range') or ''))
        return [code, content_type, body, headers]

    def _compare_latest_sources(self, tid):
        # Optional read-only diagnostic. Do not select a winner without
        # comparing the returned IDs with the site's visible list.
        self._ready()
        route = self.CATEGORY_ROUTES.get(tid)
        if not route:
            return {'error': 'unsupported category'}
        paths = [('videos', self._videos_query_path(tid, 1, 'latest')),
                 ('category-default', '/api/videos/category/' + route + '?page=1&size=20')]
        sort_route = self._site_sort_routes().get('latest')
        if sort_route:
            paths.append(('category-explicit', '/api/videos/category/' + route + '?' +
                          urlencode({'page': 1, 'size': 20, 'sort': sort_route})))
        result = []
        for label, path in paths:
            started = time.monotonic()
            data = self._get_json(path)
            rows = data.get('items', data.get('list', [])) if isinstance(data, dict) else []
            ids = [str(row.get('id', row.get('video_id'))) for row in rows[:20]
                   if isinstance(row, dict) and row.get('id', row.get('video_id')) is not None] if isinstance(rows, list) else []
            result.append({'mode': label, 'path': path, 'ids': ids,
                           'elapsed_ms': int((time.monotonic() - started) * 1000),
                           'error': self._last_error if not data else ''})
        return {'category': tid, 'sort_route': sort_route, 'sources': result}

    def action(self, action):
        if isinstance(action, str) and action.startswith('catalog_compare:'):
            return self._compare_latest_sources(action.split(':', 1)[1])
        if action == 'diagnostics':
            return {'version': self.VERSION,
                    'proxy_mode': getattr(self, '_proxy_mode', 'uninitialized'),
                    'cover_mode': getattr(self, '_cover_mode', 'uninitialized'),
                    'proxy_alive': bool(getattr(self, '_http_server', None)),
                    'last_api_error': getattr(self, '_last_error', ''),
                    'cover_diagnostics': dict(getattr(self, '_cover_diagnostics', {})),
                    'catalog_diagnostics': dict(getattr(self, '_catalog_diagnostics', {})),
                    'catalog_requests': list(getattr(self, '_catalog_requests', {}).values()),
                    'site_sort_routes': dict((getattr(self, '_site_sort_cache', None) or {}).get('routes', {}))}
        return {}

    def destroy(self):
        if hasattr(self, '_index_session') and self._index_session is not self.session:
            self._index_session.close()
        server = getattr(self, '_http_server', None)
        if server is not None:
            server.shutdown()
            server.server_close()
            self._http_server = None
        if hasattr(self, 'session'):
            self.session.close()
        return 'ok'

# === END OF FILE ===
