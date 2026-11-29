# -*- coding: utf-8 -*-
"""Jianpian CatVod source for WebHTV iOS / Android.
API shapes: existing _unused/py/新荐片.py and public H5 documentation
(wzmwayne/vidlink, September 2026). No JAR or native P2P dependency.
"""
import copy
import json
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
CLASSES = (("1", "電影"), ("2", "電視劇"), ("3", "動漫"),
           ("4", "綜藝"), ("67", "短劇"))
FILTERS = json.loads(r'''{"1":[{"key":"type","name":"類型","value":[{"n":"全部","v":""},{"n":"剧情","v":"1"},{"n":"爱情","v":"2"},{"n":"动画","v":"3"},{"n":"喜剧","v":"4"},{"n":"战争","v":"5"},{"n":"歌舞","v":"6"},{"n":"古装","v":"7"},{"n":"奇幻","v":"8"},{"n":"冒险","v":"9"},{"n":"动作","v":"10"},{"n":"科幻","v":"11"},{"n":"悬疑","v":"12"},{"n":"犯罪","v":"13"},{"n":"家庭","v":"14"},{"n":"传记","v":"15"},{"n":"运动","v":"16"},{"n":"同性","v":"17"},{"n":"惊悚","v":"18"},{"n":"情色","v":"19"},{"n":"短片","v":"20"},{"n":"历史","v":"21"},{"n":"音乐","v":"22"},{"n":"西部","v":"23"},{"n":"武侠","v":"24"},{"n":"恐怖","v":"25"}]},{"key":"area","name":"地區","value":[{"n":"全部","v":""},{"n":"台湾","v":"6"},{"n":"日本","v":"2"},{"n":"韩国","v":"18"},{"n":"国产","v":"1"},{"n":"香港","v":"3"},{"n":"美国","v":"5"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"162"},{"n":"2025","v":"107"},{"n":"2024","v":"119"},{"n":"2023","v":"153"},{"n":"2022","v":"101"},{"n":"2021","v":"118"},{"n":"2020","v":"16"},{"n":"2019","v":"7"},{"n":"2018","v":"2"},{"n":"2017","v":"3"},{"n":"2016","v":"22"},{"n":"2015以前","v":"2015"}]},{"key":"sort","name":"排序","value":[{"n":"全部","v":""},{"n":"最新","v":"update"},{"n":"最热","v":"hot"},{"n":"评分","v":"rating"}]}],"2":[{"key":"type","name":"類型","value":[{"n":"全部","v":""},{"n":"剧情","v":"1"},{"n":"爱情","v":"2"},{"n":"动画","v":"3"},{"n":"喜剧","v":"4"},{"n":"战争","v":"5"},{"n":"歌舞","v":"6"},{"n":"古装","v":"7"},{"n":"奇幻","v":"8"},{"n":"冒险","v":"9"},{"n":"动作","v":"10"},{"n":"科幻","v":"11"},{"n":"悬疑","v":"12"},{"n":"犯罪","v":"13"},{"n":"家庭","v":"14"},{"n":"传记","v":"15"},{"n":"运动","v":"16"},{"n":"同性","v":"17"},{"n":"惊悚","v":"18"},{"n":"情色","v":"19"},{"n":"短片","v":"20"},{"n":"历史","v":"21"},{"n":"音乐","v":"22"},{"n":"西部","v":"23"},{"n":"武侠","v":"24"},{"n":"恐怖","v":"25"}]},{"key":"area","name":"地區","value":[{"n":"全部","v":""},{"n":"国产","v":"1"},{"n":"香港","v":"3"},{"n":"台湾","v":"6"},{"n":"美国","v":"5"},{"n":"韩国","v":"18"},{"n":"日本","v":"2"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"162"},{"n":"2025","v":"107"},{"n":"2024","v":"119"},{"n":"2023","v":"153"},{"n":"2022","v":"101"},{"n":"2021","v":"118"},{"n":"2020","v":"16"},{"n":"2019","v":"7"},{"n":"2018","v":"2"},{"n":"2017","v":"3"},{"n":"2016","v":"22"},{"n":"2015以前","v":"2015"}]},{"key":"sort","name":"排序","value":[{"n":"全部","v":""},{"n":"最新","v":"update"},{"n":"最热","v":"hot"},{"n":"评分","v":"rating"}]}],"3":[{"key":"type","name":"類型","value":[{"n":"全部","v":""},{"n":"剧情","v":"1"},{"n":"爱情","v":"2"},{"n":"动画","v":"3"},{"n":"喜剧","v":"4"},{"n":"战争","v":"5"},{"n":"歌舞","v":"6"},{"n":"古装","v":"7"},{"n":"奇幻","v":"8"},{"n":"冒险","v":"9"},{"n":"动作","v":"10"},{"n":"科幻","v":"11"},{"n":"悬疑","v":"12"},{"n":"犯罪","v":"13"},{"n":"家庭","v":"14"},{"n":"传记","v":"15"},{"n":"运动","v":"16"},{"n":"同性","v":"17"},{"n":"惊悚","v":"18"},{"n":"情色","v":"19"},{"n":"短片","v":"20"},{"n":"历史","v":"21"},{"n":"音乐","v":"22"},{"n":"西部","v":"23"},{"n":"武侠","v":"24"},{"n":"恐怖","v":"25"}]},{"key":"area","name":"地區","value":[{"n":"全部","v":""},{"n":"国产","v":"1"},{"n":"香港","v":"3"},{"n":"台湾","v":"6"},{"n":"美国","v":"5"},{"n":"韩国","v":"18"},{"n":"日本","v":"2"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"162"},{"n":"2025","v":"107"},{"n":"2024","v":"119"},{"n":"2023","v":"153"},{"n":"2022","v":"101"},{"n":"2021","v":"118"},{"n":"2020","v":"16"},{"n":"2019","v":"7"},{"n":"2018","v":"2"},{"n":"2017","v":"3"},{"n":"2016","v":"22"},{"n":"2015以前","v":"2015"}]},{"key":"sort","name":"排序","value":[{"n":"全部","v":""},{"n":"最新","v":"update"},{"n":"最热","v":"hot"},{"n":"评分","v":"rating"}]}],"4":[{"key":"type","name":"類型","value":[{"n":"全部","v":""},{"n":"剧情","v":"1"},{"n":"爱情","v":"2"},{"n":"动画","v":"3"},{"n":"喜剧","v":"4"},{"n":"战争","v":"5"},{"n":"歌舞","v":"6"},{"n":"古装","v":"7"},{"n":"奇幻","v":"8"},{"n":"冒险","v":"9"},{"n":"动作","v":"10"},{"n":"科幻","v":"11"},{"n":"悬疑","v":"12"},{"n":"犯罪","v":"13"},{"n":"家庭","v":"14"},{"n":"传记","v":"15"},{"n":"运动","v":"16"},{"n":"同性","v":"17"},{"n":"惊悚","v":"18"},{"n":"情色","v":"19"},{"n":"短片","v":"20"},{"n":"历史","v":"21"},{"n":"音乐","v":"22"},{"n":"西部","v":"23"},{"n":"武侠","v":"24"},{"n":"恐怖","v":"25"}]},{"key":"area","name":"地區","value":[{"n":"全部","v":""},{"n":"国产","v":"1"},{"n":"香港","v":"3"},{"n":"台湾","v":"6"},{"n":"美国","v":"5"},{"n":"韩国","v":"18"},{"n":"日本","v":"2"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"162"},{"n":"2025","v":"107"},{"n":"2024","v":"119"},{"n":"2023","v":"153"},{"n":"2022","v":"101"},{"n":"2021","v":"118"},{"n":"2020","v":"16"},{"n":"2019","v":"7"},{"n":"2018","v":"2"},{"n":"2017","v":"3"},{"n":"2016","v":"22"},{"n":"2015以前","v":"2015"}]},{"key":"sort","name":"排序","value":[{"n":"全部","v":""},{"n":"最新","v":"update"},{"n":"最热","v":"hot"},{"n":"评分","v":"rating"}]}],"67":[{"key":"category_id","name":"分類","value":[{"n":"全部","v":""},{"n":"言情","v":"70"},{"n":"爱情","v":"71"},{"n":"战神","v":"72"},{"n":"古代","v":"73"},{"n":"萌娃","v":"74"},{"n":"神医","v":"75"},{"n":"玄幻","v":"76"},{"n":"重生","v":"77"},{"n":"激情","v":"79"},{"n":"时尚","v":"82"},{"n":"剧情演绎","v":"83"},{"n":"影视","v":"84"},{"n":"人文社科","v":"85"},{"n":"二次元","v":"86"},{"n":"明星八卦","v":"87"},{"n":"随拍","v":"88"},{"n":"个人管理","v":"89"},{"n":"音乐","v":"90"},{"n":"汽车","v":"91"},{"n":"休闲","v":"92"},{"n":"校园教育","v":"93"},{"n":"游戏","v":"94"},{"n":"科普","v":"95"},{"n":"科技","v":"96"},{"n":"时政社会","v":"97"},{"n":"萌宠","v":"98"},{"n":"体育","v":"99"},{"n":"穿越","v":"80"},{"n":"闪婚","v":"112"}]},{"key":"sort","name":"排序","value":[{"n":"全部","v":""},{"n":"最新","v":"update"},{"n":"最热","v":"hot"}]}]}''')
LIMIT = 24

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
        return self.categoryContent("1", 1, True, {"sort": "hot"})

    def categoryContent(self, tid, pg, filter=False, extend=None):
        tid, pg = str(tid), page_number(pg)
        if tid not in dict(CLASSES):
            return {"list": [], "page": pg, "pagecount": pg}
        extend = extend if isinstance(extend, dict) else {}
        params = {"fcate_pid": tid, "page": pg, "limit": LIMIT, "area": "0",
                  "year": "0", "type": "0", "sort": "update"}
        for row in FILTERS[tid]:
            key = row["key"]
            value = string(extend.get(key))
            if value and value in {x["v"] for x in row["value"]}:
                params[key] = value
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
