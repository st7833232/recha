# -*- coding: utf-8 -*-
# @Author  : Doubebly
# @Time    : 2025/6/14 21:01
import re
import html
import urllib.error
import sys
import urllib.request
import urllib.parse
from lxml import etree
sys.path.append('..')
from base.spider import Spider


class Spider(Spider):

    def getName(self):
        return "MissAV"

    def init(self, extend):
        self.home_url = 'https://missav.ws'
        self.home_path = '/dm339'
        self.legacy_hosts = {'missav.ai', 'www.missav.ai', 'missav.ws', 'www.missav.ws'}
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "accept-language": "zh-TW,zh;q=0.9,en;q=0.5",
            "cache-control": "no-cache",
            "pragma": "no-cache",
            "priority": "u=0, i",
            "sec-ch-ua-mobile": "?0",
            "sec-fetch-dest": "document",
            "sec-fetch-mode": "navigate",
            "sec-fetch-site": "none",
            "sec-fetch-user": "?1",
            "upgrade-insecure-requests": "1"
        }

    def _page_id(self, value):
        # Normalize source-page identifiers independently of the site origin.
        if not isinstance(value, str) or not value.strip():
            return ''
        try:
            url = urllib.parse.urlsplit(
                urllib.parse.urljoin(self.home_url + '/', value.strip()))
            if url.scheme not in ('http', 'https') or url.hostname not in self.legacy_hosts:
                return ''
            return urllib.parse.urlunsplit(('', '', url.path or '/', url.query, ''))
        except ValueError:
            return ''

    def _page_url(self, value):
        path = self._page_id(value)
        if not path:
            raise RuntimeError('Playback P02: unexpected page origin')
        return self.home_url + path

    def _listing_url(self, value, page):
        url = urllib.parse.urlsplit(self._page_url(value))
        query = [(key, val) for key, val in urllib.parse.parse_qsl(
            url.query, keep_blank_values=True) if key != 'page']
        query.append(('page', str(page)))
        return urllib.parse.urlunsplit(url._replace(query=urllib.parse.urlencode(query)))

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def homeContent(self, filter):
        return {
            'class': [
                {'type_id': '/actresses', 'type_name': '女優一覽'},
                {'type_id': '/actresses/ranking', 'type_name': '女優排行 JUN 2025'},
                # {'type_id': '/genres', 'type_name': '類型'},
                # {'type_id': '/makers', 'type_name': '發行商'},
                {'type_id': '/genres/VR', 'type_name': 'VR'},
                {'type_id': '/dm265/chinese-subtitle', 'type_name': '中文字幕'},
                {'type_id': '/dm514/new', 'type_name': '最近更新'},
                {'type_id': '/dm588/release', 'type_name': '新作上市'},
                {'type_id': '/dm621/uncensored-leak', 'type_name': '無碼流出'},
                {'type_id': '/dm291/today-hot', 'type_name': '今日熱門'},
                {'type_id': '/dm169/weekly-hot', 'type_name': '本週熱門'},
                {'type_id': '/dm257/monthly-hot', 'type_name': '本月熱門'},
                {'type_id': '/dm23/siro', 'type_name': 'SIRO'},
                {'type_id': '/dm20/luxu', 'type_name': 'LUXU'},
                {'type_id': '/dm17/gana', 'type_name': 'GANA'},
                {'type_id': '/dm862/maan', 'type_name': 'PRESTIGE PREMIUM'},
                {'type_id': '/dm23/scute', 'type_name': 'S-CUTE'},
                {'type_id': '/dm19/ara', 'type_name': 'ARA'},
                {'type_id': '/dm621/uncensored-leak', 'type_name': '無碼流出'},
                {'type_id': '/dm99/fc2', 'type_name': 'FC2'},
                {'type_id': '/dm319995/heyzo', 'type_name': 'HEYZO'},
                {'type_id': '/dm29/tokyohot', 'type_name': '東京熱'},
                {'type_id': '/dm695579/1pondo', 'type_name': '一本道'},
                {'type_id': '/dm1271239/caribbeancom', 'type_name': 'Caribbeancom'},
                {'type_id': '/dm14081/caribbeancompr', 'type_name': 'Caribbeancompr'},
                {'type_id': '/dm1117248/10musume', 'type_name': '10musume'},
                {'type_id': '/dm370414/pacopacomama', 'type_name': 'pacopacomama'},
                {'type_id': '/dm135/gachinco', 'type_name': 'Gachinco'},
                {'type_id': '/dm29/xxxav', 'type_name': 'XXX-AV'},
                {'type_id': '/dm24/marriedslash', 'type_name': '人妻斬'},
                {'type_id': '/dm19/naughty4610', 'type_name': '頑皮 4610'},
                {'type_id': '/dm22/naughty0930', 'type_name': '頑皮 0930'},
                {'type_id': '/dm34/madou', 'type_name': '麻豆傳媒'},
                {'type_id': '/dm17/twav', 'type_name': 'TWAV'},
                {'type_id': '/dm15/furuke', 'type_name': 'Furuke'},
                {'type_id': '/klive', 'type_name': '韓國直播'},
                {'type_id': '/clive', 'type_name': '中國直播'},
            ],
            'filters': {}
        }

    @staticmethod
    def _format_duration(value, numeric_seconds=False):
        value = str(value or '').strip()
        if numeric_seconds and re.fullmatch(r'\d+(?:\.\d+)?', value):
            if len(value) > 16:
                return ''
            total = int(float(value))
        elif re.fullmatch(r'\d{1,4}:\d{2}(?::\d{2})?', value):
            fields = [int(part) for part in value.split(':')]
            if fields[-1] >= 60 or (len(fields) == 3 and fields[1] >= 60):
                return ''
            total = fields[0] * 60 + fields[1] if len(fields) == 2 else (
                fields[0] * 3600 + fields[1] * 60 + fields[2])
        else:
            match = re.fullmatch(r'PT(?:(\d{1,4})H)?(?:(\d{1,6})M)?(?:(\d{1,6})S)?', value, re.I)
            if not match or not any(match.groups()):
                return ''
            hours, minutes, seconds = [int(part or 0) for part in match.groups()]
            total = hours * 3600 + minutes * 60 + seconds
        if not 0 < total <= 864000:
            return ''
        return f'{total // 3600:02d}:{total // 60 % 60:02d}:{total % 60:02d}'

    def _card_duration(self, card):
        # Use listing-card metadata and thumbnail overlays only.
        # No per-video page requests or playback requests.
        for value in card.xpath('.//@data-duration | .//*[@itemprop="duration"]/@content | .//*[@itemprop="duration"]/@datetime'):
            duration = self._format_duration(value, numeric_seconds=True)
            if duration:
                return duration
        for node in card.xpath('./div[1]//*[self::span or self::time or self::div]'):
            value = ' '.join(node.itertext()).strip()
            duration = self._format_duration(value)
            if duration:
                return duration
        return ''

    def homeVideoContent(self):
        video_list = []
        res = self.api_req(self._page_url(self.home_path))
        # print(res)
        if res == 'False':
            return {'list': [],'parse': 0,'jx': 0}

        root = etree.HTML(res)
        data_list = root.xpath('//div[contains(@class,"thumbnail group")]')
        # print(len(data_list))
        for i in data_list:
            names = i.xpath('./div[2]/a/text()')
            # print(names)
            if len(names) > 0:
                name = names[0].strip()
                if len(name) > 0:
                    href = self._page_id(i.xpath('./div[2]/a/@href')[0])
                    if not href:
                        continue
                    pic = i.xpath('./div[1]/a/img/@data-src')[0]
                    # print(pic)
                    video_list.append(
                        {
                            'vod_id': href,
                            'vod_name': name,
                            'vod_pic': pic,
                            'vod_remarks': self._card_duration(i),
                            'style': {'type': 'rect','ratio': 1.5}
                        }
                    )

        return {
            'list': video_list,
            'parse': 0,
            'jx': 0
        }

    def categoryContent(self, cid, page, filter, ext):
        a = ['/actresses', '/actresses/ranking']
        b = ['/genres', '/makers']
        video_list = []
        res = self.api_req(self._listing_url(cid, page))
        # print(res)
        if res == 'False':
            return {'list': [], 'parse': 0, 'jx': 0}
        root = etree.HTML(res)
        if cid in a:
            data_list = root.xpath('//div[contains(@class,"space-y-4")]')
            for i in data_list:
                names = i.xpath('./div/a/h4/text()')
                # print(names)
                if len(names) > 0:
                    name = names[0].strip()
                    href = self._page_id(i.xpath('./div/a/@href')[0])
                    if not href:
                        continue
                    pics = i.xpath('./a/div/img/@src')
                    if len(pics) > 0:
                        pic = pics[0]
                    else:
                        pic = 'https://img.icons8.com/?size=256w&id=l24cyKyOwOjt&format=png'
                    # print(pic)
                    # remarks = i.xpath('./div/a/p[1]/text()')[0] + ' ' + i.xpath('./div/a/p[2]/text()')[0]
                    # print(remarks)
                    video_list.append(
                        {
                            'vod_id': href,
                            'vod_name': name,
                            'vod_pic': pic,
                            'vod_remarks': '',
                            'vod_tag': 'folder',
                            'style': {"type": "oval"}
                        }
                    )
        elif cid in b:
            pass
        else:
            data_list = root.xpath('//div[contains(@class,"thumbnail group")]')
            for i in data_list:
                names = i.xpath('./div[2]/a/text()')
                # print(names)
                if len(names) > 0:
                    name = names[0].strip()
                    if len(name) > 0:
                        href = self._page_id(i.xpath('./div[2]/a/@href')[0])
                        if not href:
                            continue
                        pic = i.xpath('./div[1]/a/img/@data-src')[0]
                        # print(pic)
                        video_list.append(
                            {
                                'vod_id': href,
                                'vod_name': name,
                                'vod_pic': pic,
                                'vod_remarks': self._card_duration(i),
                                'style': {'type': 'rect', 'ratio': 1.5}
                            }
                        )
        return {'list': video_list, 'parse': 0, 'jx': 0}

    def _play_headers(self):
        return {
            "User-Agent": self.headers["User-Agent"],
            "Origin": self.home_url,
            "Referer": self.home_url.rstrip("/") + "/",
            "Accept": "*/*",
        }

    @staticmethod
    def _js_string(literal):
        """Read a JS string literal without executing code."""
        escapes = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\b',
                   'f': '\f', 'v': '\v', '0': '\0'}
        def replace(match):
            code = match.group(0)[1:]
            if code.startswith(('u', 'x')) and len(code) in (3, 5):
                return chr(int(code[1:], 16))
            if code in ('\n', '\r', '\r\n'):
                return ''
            return escapes.get(code, code)
        return re.sub(r'\\(?:u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])',
                      replace, literal[1:-1])

    @classmethod
    def _unpack_script(cls, script):
        if len(script) > 262144 or not re.search(
                r'eval\s*\(\s*function\s*\(\s*p\s*,\s*a\s*,\s*c\s*,\s*k\s*,\s*e\s*,\s*[dr]\s*\)', script):
            return ''
        quoted = r'''(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")'''
        match = re.search(r'\}\s*\(\s*(' + quoted + r')\s*,\s*(\d{1,3})\s*,\s*(\d{1,5})\s*,\s*(' + quoted + r')\s*\.split\(\s*[\'"]\|[\'"]\s*\)', script, re.DOTALL)
        if not match:
            return ''
        radix, count = int(match[2]), int(match[3])
        if not 2 <= radix <= 62 or not 0 <= count <= 4096:
            return ''
        alphabet = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
        words = cls._js_string(match[4]).split('|')
        def key(number):
            token = alphabet[number % radix]
            while number >= radix:
                number //= radix
                token = alphabet[number % radix] + token
            return token
        table = {key(i): word for i, word in enumerate(words[:count]) if word}
        payload = cls._js_string(match[1])
        parts, offset, size = [], 0, 0
        for item in re.finditer(r'\b\w+\b', payload, re.ASCII):
            chunk = payload[offset:item.start()] + table.get(item.group(), item.group())
            size += len(chunk)
            if size > 524288:
                return ''
            parts.append(chunk)
            offset = item.end()
        tail = payload[offset:]
        if size + len(tail) > 524288:
            return ''
        parts.append(tail)
        return ''.join(parts)

    def _playlist_candidates(self, page):
        # Inspect static packed source declarations, not browser sessions.
        # Reference: vget-cli extraction/base.py and extraction/missav.py.
        pattern = r'''https?://[^\s"'<>\\]+?\.m3u8(?:\?[^\s"'<>\\]*)?'''
        candidates = []
        def collect(text):
            text = html.unescape(text).replace(r'\/', '/')
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                url = match.group()
                try:
                    parsed = urllib.parse.urlsplit(url)
                    if parsed.hostname and not parsed.username and not parsed.password:
                        candidates.append(url)
                except ValueError:
                    continue
        for script in re.finditer(r'<script\b[^>]*>(.*?)</script\s*>', page, re.I | re.S):
            unpacked = self._unpack_script(script.group(1))
            if unpacked:
                collect(unpacked)
        collect(page)
        return list(dict.fromkeys(candidates))

    def detailContent(self, did):
        if not did or not did[0]:
            return {'list': [], 'parse': 0, 'jx': 0}

        ids = self._page_id(str(did[0]))
        if not ids:
            return {'list': [], 'parse': 0, 'jx': 0}
        # Return the detail immediately. Resolve the page only when playback
        # is requested, so an unavailable stream cannot block the detail UI.
        pid = 'page:' + urllib.parse.quote(ids, safe='')
        return {
            'list': [{
                'type_name': '',
                'vod_id': ids,
                'vod_name': '',
                'vod_remarks': '',
                'vod_year': '',
                'vod_area': '',
                'vod_actor': '',
                'vod_director': '',
                'vod_content': '',
                'vod_play_from': 'MissAV',
                'vod_play_url': f'01${pid}',
            }],
            'parse': 0,
            'jx': 0
        }

    def searchContent(self, key, quick, page='1'):
        wd = urllib.parse.quote(str(key), safe='')
        video_list = []
        res = self.api_req(self._listing_url(f'/search/{wd}', page))
        if res == 'False':
            return {'list': [], 'parse': 0, 'jx': 0}
        root = etree.HTML(res)
        data_list = root.xpath('//div[contains(@class,"thumbnail group")]')
        # print(len(data_list))
        for i in data_list:
            names = i.xpath('./div[2]/a/text()')
            # print(names)
            if len(names) > 0:
                name = names[0].strip()
                if len(name) > 0:
                    href = self._page_id(i.xpath('./div[2]/a/@href')[0])
                    if not href:
                        continue
                    pic = i.xpath('./div[1]/a/img/@data-src')[0]
                    # print(pic)
                    video_list.append(
                        {
                            'vod_id': href,
                            'vod_name': name,
                            'vod_pic': pic,
                            'vod_remarks': self._card_duration(i),
                            'style': {'type': 'rect', 'ratio': 1.5}
                        }
                    )

        return {
            'list': video_list,
            'parse': 0,
            'jx': 0
        }

    def _read_hls_manifest(self, url, headers):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=3) as response:
                raw = response.read(65537)
                final_url = response.geturl()
            # A bounded diagnostic sample is not a limit on valid media.
            # Inspect complete lines only when the response exceeds the sample.
            truncated = len(raw) > 65536
            if truncated:
                raw = raw[:65536].rsplit(b'\n', 1)[0] if b'\n' in raw[:65536] else b''
            text = raw.decode('utf-8-sig', errors='replace').lstrip()
            if not text or text.splitlines()[0].strip() != '#EXTM3U':
                return '', final_url, 'not HLS'
            if truncated:
                variants, segments = self._hls_entries(text)
                if not variants and not segments and '#EXT-X-PART:' not in text:
                    return '', final_url, 'no entries in diagnostic prefix'
            return text, final_url, 'OK'
        except urllib.error.HTTPError as exc:
            return '', url, f'HTTP {exc.code}'
        except (OSError, ValueError) as exc:
            return '', url, type(exc).__name__

    def _hls_entries(self, text):
        variants, segments = [], []
        pending = False
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith('#EXT-X-STREAM-INF:'):
                pending = True
            elif not line.startswith('#'):
                if pending:
                    variants.append(line)
                    pending = False
                else:
                    segments.append(line)
        return variants, segments

    def _probe_hls(self, url, headers):
        # Diagnose one manifest chain without downloading media segments.
        # Keep the original playback URL and let the player select quality.
        text, final_url, status = self._read_hls_manifest(url, headers)
        if status != 'OK':
            return 'master: ' + status
        variants, segments = self._hls_entries(text)
        if variants:
            child_url = urllib.parse.urljoin(final_url, variants[0])
            if urllib.parse.urlsplit(child_url).scheme not in ('http', 'https'):
                return 'child: invalid scheme'
            child, _, status = self._read_hls_manifest(child_url, headers)
            if status != 'OK':
                return 'child: ' + status
            nested, segments = self._hls_entries(child)
            if nested:
                print('[HLS] Nested master; deeper inspection delegated to player')
                return 'OK'
        if not segments:
            if '#EXT-X-PART:' in (child if variants else text):
                return 'OK'
            return 'media: no segment entries'
        print('[HLS] Media playlist contains segment entries; segment transport unverified')
        return 'OK'

    def playerContent(self, flag, pid, vipFlags):
        result = {"url": "", "header": self._play_headers(), "parse": 0, "jx": 0}
        if not isinstance(pid, str) or not pid:
            raise RuntimeError('Playback P01: missing episode ID')

        if pid.startswith('page:'):
            page_id = urllib.parse.unquote(pid[5:])
            page_url = self._page_url(page_id)

            page = self.api_req(page_url, strict=True)
            candidates = self._playlist_candidates(page)
            if not candidates:
                raise RuntimeError(
                    'Playback P03: no HLS URL in static or packed page declarations; '
                    'source must provide a supported playback endpoint')

            failures = []
            for candidate in candidates[:3]:
                status = self._probe_hls(candidate, result["header"])
                if status == 'OK':
                    pid = candidate
                    break
                if status.endswith(('HTTP 401', 'HTTP 403')):
                    raise RuntimeError(
                        'Playback P07: media access refused (' + status +
                        '); use a source-authorized playback method')
                failures.append(status)
            else:
                raise RuntimeError(
                    'Playback P06: HLS validation failed (' +
                    ', '.join(failures) + ')')
            print('[MissAV] Playback P05: HLS manifest validated')

        if not pid.startswith(('https://', 'http://')):
            raise RuntimeError('Playback P04: invalid media URL')
        result["url"] = pid
        return result

    def localProxy(self, params):
        pass

    def destroy(self):
        return '正在Destroy'

    def api_req(self, url, strict=False):
        try:
            request = urllib.request.Request(url, headers=self.headers)
            with urllib.request.urlopen(request, timeout=12) as response:
                return response.read().decode('utf-8', errors='replace')
        except urllib.error.HTTPError as exc:
            message = f'Playback N01: page HTTP {exc.code}'
            if strict:
                raise RuntimeError(message) from None
            print('[MissAV] ' + message)
        except (OSError, ValueError) as exc:
            message = f'Playback N02: page request failed ({type(exc).__name__})'
            if strict:
                raise RuntimeError(message) from None
            print('[MissAV] ' + message)
        return 'False'


if __name__ == '__main__':
    pass
