# -*- coding: utf-8 -*-
"""Jianpian CatVod source for WebHTV iOS / Android.
API shapes: existing _unused/py/新荐片.py and public H5 documentation
(wzmwayne/vidlink, September 2026). No JAR or native P2P dependency.
"""
import copy
import re
import time
from urllib.parse import urlencode, urljoin, urlsplit
from base.spider import Spider as BaseSpider

try:
    import requests
except ImportError:
    requests = None

HOSTS = ("https://h5.jianpianips1.com", "https://api.ubj83.com",
         "https://ev5356.970xw.com")
UA = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
CLASSES = (("88", "推薦"), ("99", "Netflix"), ("1", "電影"), ("2", "電視劇"),
           ("67", "短劇"), ("3", "動漫"), ("4", "綜藝"), ("50", "紀錄片"),
           ("0", "全部影片"))


def options(key, name, pairs):
    values = [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for n, v in pairs]
    return {"key": key, "name": name, "value": values}


TYPES = options("type", "類型", [
    ('剧情', '1'), ('爱情', '2'), ('动画', '3'), ('喜剧', '4'),
    ('战争', '5'), ('歌舞', '6'), ('古装', '7'), ('奇幻', '8'),
    ('冒险', '9'), ('动作', '10'), ('科幻', '11'), ('悬疑', '12'),
    ('犯罪', '13'), ('家庭', '14'), ('传记', '15'), ('运动', '16'),
    ('同性', '17'), ('惊悚', '18'), ('情色', '19'), ('短片', '20'),
    ('历史', '21'), ('音乐', '22'), ('西部', '23'), ('武侠', '24'),
    ('恐怖', '25'),
])
AREAS = options("area", "地區", [
    ('国产', '1'), ('香港', '3'), ('台湾', '6'), ('美国', '5'),
    ('韩国', '18'), ('日本', '2'),
])
# 2027 is a client selection. Resolve its non-sequential server ID on demand.
YEARS = options("year", "年份", [
    ('2027', '2027'), ('2026', '162'), ('2025', '107'), ('2024', '119'),
    ('2023', '153'), ('2022', '101'), ('2021', '118'), ('2020', '16'),
    ('2019', '7'), ('2018', '2'), ('2017', '3'), ('2016', '22'),
    ('2015以前', '2015'),
])
SORTS = [("最新", "update"), ("最热", "hot"), ("评分", "rating")]
SHORT_TYPES = options("category_id", "分類", [
    ('言情', '70'), ('爱情', '71'), ('战神', '72'), ('古代', '73'),
    ('萌娃', '74'), ('神医', '75'), ('玄幻', '76'), ('重生', '77'),
    ('激情', '79'), ('时尚', '82'), ('剧情演绎', '83'), ('影视', '84'),
    ('人文社科', '85'), ('二次元', '86'), ('明星八卦', '87'), ('随拍', '88'),
    ('个人管理', '89'), ('音乐', '90'), ('汽车', '91'), ('休闲', '92'),
    ('校园教育', '93'), ('游戏', '94'), ('科普', '95'), ('科技', '96'),
    ('时政社会', '97'), ('萌宠', '98'), ('体育', '99'), ('穿越', '80'),
    ('闪婚', '112'),
])
FILTERS = {tid: [TYPES, AREAS, YEARS, options("sort", "排序", SORTS)]
           for tid in ("0", "1", "2", "3", "4", "50")}
FILTERS["67"] = [SHORT_TYPES, options("sort", "排序", SORTS[:2])]
# H5 returns 15 rows even when a larger limit is requested.
LIMIT = 15

def string(v):
    if isinstance(v, dict):
        return string(v.get("name") or v.get("title") or v.get("year"))
    if isinstance(v, list):
        return " / ".join(filter(None, map(string, v)))
    return str(v).strip() if v is not None else ""

def rows(v):
    if isinstance(v, dict):
        v = v.get("list", v.get("items", []))
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []

def http_url(v):
    v = string(v)
    if v.startswith("//"):
        v = "https:" + v
    try:
        u = urlsplit(v)
        return v if u.scheme in ("http", "https") and u.hostname and not u.username and not u.password else ""
    except ValueError:
        return ""

def page_number(v):
    try:
        return max(1, int(v))
    except (TypeError, ValueError):
        return 1

def label(v):
    return string(v).replace("#", "＃").replace("$", "＄")

class Spider(BaseSpider):
    def __init__(self):
        super().__init__()
        self.hosts = HOSTS
        self.preferred = {}
        self.image_hosts = {}
        self.headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
        self._short_ids = set()
        self._year_ids = {}
        self._previews = {}

    def getName(self):
        return "薦片"

    def init(self, extend=""):
        # No network on init. Avoid blocking both clients on config loading.
        pass

    def _log(self, msg):
        try:
            self.log("Jianpian " + msg)
        except Exception:
            pass

    def _request(self, host, path, params=None):
        headers = dict(self.headers, Referer=host + "/")
        url = host + path
        if params:
            url += "?" + urlencode(params)
        response = (requests.get(url, headers=headers, timeout=5)
                    if requests is not None else
                    self.fetch(url, headers=headers, timeout=5))
        status = getattr(response, "status_code", 200)
        if status != 200:
            raise ValueError("HTTP " + str(status))
        data = response.json()
        if not isinstance(data, dict) or "data" not in data:
            raise ValueError("unexpected JSON shape")
        if "code" in data and str(data["code"]) not in ("0", "1", "200"):
            raise ValueError("upstream code " + str(data["code"]))
        return data

    def _api(self, path, params=None, kind="list"):
        preferred = self.preferred.get(kind)
        hosts = ([preferred] if preferred else []) + [h for h in self.hosts if h != preferred]
        for host in hosts:
            try:
                result = self._request(host, path, params)
                payload = result["data"]
                if kind in ("list", "shortlist", "search") and not isinstance(payload, (list, dict)):
                    raise ValueError("invalid list")
                if kind in ("detail", "shortdetail") and not isinstance(payload, dict):
                    raise ValueError("invalid detail")
                self.preferred[kind] = host
                return host, result
            except Exception as err:
                self._log(path + " " + host + ": " + type(err).__name__)
        return "", None

    def _image_root(self, host):
        if not host:
            return ""
        cached = self.image_hosts.get(host)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        root = ""
        for path in ("/api/v2/settings/resourceDomainConfig", "/api/appAuthConfig"):
            try:
                d = self._request(host, path).get("data", {})
                if not isinstance(d, dict):
                    continue
                for raw in string(d.get("imgDomain")).split(","):
                    raw = raw.strip()
                    if raw:
                        root = http_url(raw if raw.startswith(("http://", "https://", "//")) else "https://" + raw)
                    if root:
                        break
                if root:
                    break
            except Exception:
                continue
        self.image_hosts[host] = (time.monotonic() + (3600 if root else 60), root)
        return root

    def _picture(self, item, host):
        for key in ("thumbnail", "tvimg", "cover_image", "path"):
            raw = string(item.get(key))
            if not raw or raw.lower().startswith(("data:", "javascript:", "blob:")):
                continue
            direct = http_url(raw)
            if direct:
                return direct
            root = self._image_root(host)
            if root and not urlsplit(raw).scheme:
                return http_url(urljoin(root.rstrip("/") + "/", raw))
        return ""

    def _is_short(self, item, tid):
        if str(tid) == "67":
            return True
        cats = item.get("res_categories", [])
        top = item.get("top_category", {})
        if isinstance(top, dict):
            cats = (cats if isinstance(cats, list) else []) + [top]
        return any(str(x.get("id")) == "67" or string(x.get("name")) in ("短剧", "短劇")
                   for x in rows(cats))

    def _item(self, item, host, tid=""):
        ident = string(item.get("id") or item.get("vid"))
        title = string(item.get("title") or item.get("name"))
        if not ident.isdigit() or not title:
            return None
        short = self._is_short(item, tid)
        if short:
            self._short_ids.add(ident)
        # Preserve ordinary numeric IDs for existing history. Short dramas use
        # the same suffix as the previous archived Python implementation.
        return {"vod_id": ident + ("@67" if short else ""), "vod_name": title,
                "vod_pic": self._picture(item, host),
                "vod_remarks": string(item.get("mask") or item.get("playlist")),
                "vod_year": string(item.get("years") or item.get("year")),
                "vod_score": string(item.get("score"))}

    def _page(self, host, result, pg, limit, tid=""):
        if result is None:
            return {"list": [], "page": pg, "pagecount": pg, "limit": limit,
                    "msg": "Jianpian upstream unavailable"}
        payload = result.get("data")
        raw = rows(payload)
        items = []
        seen = set()
        for item in raw:
            v = self._item(item, host, tid)
            if v and v["vod_id"] not in seen:
                seen.add(v["vod_id"])
                items.append(v)
        total = result.get("total", payload.get("total") if isinstance(payload, dict) else None)
        try:
            total = int(total)
        except (TypeError, ValueError):
            total = None
        out = {"list": items, "page": pg, "limit": limit}
        if total is not None and total >= 0:
            out.update(total=total, pagecount=max(1, (total + limit - 1)//limit))
        else:
            out["pagecount"] = pg + 1 if len(raw) >= limit else pg
        return out

    def homeContent(self, filter=False):
        return {"class": [{"type_id": k, "type_name": v} for k, v in CLASSES],
                "filters": copy.deepcopy(FILTERS),
                "list": self.homeVideoContent()["list"]}

    def homeVideoContent(self):
        return self._preview("88") or self.categoryContent("1", 1, True, {"sort": "hot"})

    def _preview(self, tid):
        cached = self._previews.get(tid)
        if cached and cached[0] > time.monotonic():
            return copy.deepcopy(cached[1])
        host, result = self._api("/api/dyTag/hand_data", {"category_id": tid}, "home")
        sections = (result or {}).get("data")
        if isinstance(sections, dict):
            # H5 previews six cards per section. CatVod has a single flat list.
            cards = [item for section in sections.values() for item in rows(section)[:6]]
            if cards:
                page = self._page(host, {"data": cards, "total": len(cards)}, 1, len(cards))
                if page["list"]:
                    page["total"] = len(page["list"])
                    self._previews[tid] = (time.monotonic() + 60, copy.deepcopy(page))
                    return page
        return None

    def _year_id(self, tid, year):
        if (tid, year) in self._year_ids:
            return self._year_ids[tid, year]
        _, result = self._api("/api/crumb/filterOptions", {"fcate_pid": tid}, "options")
        for group in rows((result or {}).get("data")):
            if group.get("key") != "year":
                continue
            for option in rows(group.get("data")):
                ident = string(option.get("id"))
                if string(option.get("name")) == year and ident.isdigit() and int(ident) > 0:
                    self._year_ids[tid, year] = ident
                    return ident
        return ""

    def categoryContent(self, tid, pg, filter=False, extend=None):
        tid, pg = str(tid), page_number(pg)
        if tid not in dict(CLASSES):
            return {"list": [], "page": pg, "pagecount": pg}
        if tid in ("88", "99"):
            if pg == 1:
                if tid == "88":
                    return self.homeVideoContent()
                return self._preview(tid) or self._page("", None, pg, LIMIT, tid)
            return {"list": [], "page": pg, "pagecount": 1, "limit": LIMIT}
        extend = extend if isinstance(extend, dict) else {}
        # H5 sends all the fields with blank values for 全部, including on shortList.
        parent = "" if tid == "0" else tid
        params = {"fcate_pid": parent, "category_id": "", "area": "", "year": "",
                  "type": "", "sort": "", "page": pg, "limit": LIMIT}
        for row in FILTERS[tid]:
            key = row["key"]
            value = string(extend.get(key))
            if value and value in {x["v"] for x in row["value"]}:
                params[key] = value
        if params["year"] == "2027":
            params["year"] = self._year_id(parent, "2027")
            if not params["year"]:
                return {"list": [], "page": pg, "pagecount": pg, "limit": LIMIT,
                        "msg": "薦片尚未提供可用的 2027 年份代碼，請稍後再試。"}
        path = "/api/crumb/shortList" if tid == "67" else "/api/crumb/list"
        host, result = self._api(path, params, "shortlist" if tid == "67" else "list")
        # Older category APIs use category_id instead of fcate_pid.
        if result is None and tid != "67":
            params["category_id"] = params.pop("fcate_pid")
            host, result = self._api(path, params, "list")
        return self._page(host, result, pg, LIMIT, tid)

    def searchContent(self, key, quick=False, pg="1"):
        pg = page_number(pg)
        if not string(key):
            return {"list": [], "page": pg, "pagecount": pg}
        host, result = self._api("/api/v2/search/videoV2",
                                 {"key": string(key), "page": pg}, "search")
        return self._page(host, result, pg, 10)

    def _play_groups(self, node):
        groups = {}
        def add(name, episodes):
            name = label(name) or "線上點播"
            group = groups.setdefault(name, [])
            seen = set(group)
            for i, ep in enumerate(rows(episodes), 1):
                url = http_url(ep.get("url"))
                if not url or "#" in url or "$" in url:
                    continue
                epname = label(ep.get("source_name") or ep.get("title") or ep.get("weight")) or str(i)
                pair = epname + "$" + url
                if pair not in seen:
                    group.append(pair)
                    seen.add(pair)
        for key in ("source_list_source", "vip_source_list_source"):
            for line in rows(node.get(key)):
                add(line.get("name"), line.get("source_list"))
        for ep in rows(node.get("playlist")):
            add(ep.get("source_config_name") or "線上點播", [ep])
        add("線上點播", node.get("new_m3u8_list"))
        return [(name, "#".join(episodes)) for name, episodes in groups.items() if episodes]

    def detailContent(self, ids):
        value = string(ids[0] if isinstance(ids, (list, tuple)) and ids else ids)
        ident, _, tag = value.partition("@")
        if not ident.isdigit():
            return {"list": []}
        is_short = tag == "67" or ident in self._short_ids
        if is_short:
            host, result = self._api("/api/detail", {"vid": ident}, "shortdetail")
        else:
            host, result = self._api("/api/video/detailv2", {"id": ident}, "detail")
        if result is None:
            return {"list": [], "msg": "Jianpian detail unavailable"}
        node = result["data"]
        vod = self._item(dict(node, id=ident), host, "67" if is_short else "")
        if not vod:
            return {"list": []}
        groups = self._play_groups(node)
        vod.update(vod_id=value, type_name=string(node.get("types")),
                   vod_area=string(node.get("area")),
                   vod_actor=string(node.get("actors")),
                   vod_director=string(node.get("directors")),
                   vod_content=string(node.get("description")),
                   vod_play_from="$$$".join(x[0] for x in groups),
                   vod_play_url="$$$".join(x[1] for x in groups))
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags=None):
        url = http_url(id)
        if not url:
            return {"parse": 0, "jx": 0, "url": ""}
        return {"parse": 0, "jx": 0, "url": url, "header": {"User-Agent": UA}}

    def isVideoFormat(self, url):
        return bool(http_url(url) and urlsplit(url).path.lower().endswith((".m3u8", ".mp4")))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        pass
