"""Live API smoke test; no video files downloaded, no credentials printed."""
from test_jianpian import m
import sys
import requests

class Probe(m.Spider):
    def _log(self, msg):
        print(msg, flush=True)

s = Probe()
failed = []
def report(name, ok, detail=""):
    print(name, "PASS" if ok else "FAIL", detail, flush=True)
    if not ok:
        failed.append(name)

def inspect_catalog():
    """Compare public catalog metadata and ordering without logging URLs."""
    def read(path, **params):
        try:
            return s._request(m.HOSTS[0], path, params)
        except Exception as exc:
            print("CATALOG", path, type(exc).__name__, str(exc)[:60] if isinstance(exc, ValueError) else "")
            return {}

    def sample(items):
        return [(x.get("id"), m.string(x.get("title"))[:20], m.string(x.get("years"))) for x in items[:4]]

    menu = m.rows(read("/api/term/home_fenlei").get("data"))
    print("MENU", [(v.get("id"), v.get("name"), v.get("abbr")) for v in menu][:12])
    for tid in ("1", "2", "3", "4", "50", "67"):
        options = m.rows(read("/api/crumb/filterOptions", fcate_pid=tid).get("data"))
        print("OPTIONS", tid, {g["key"]: [(v.get("name"), v.get("id"))
              for v in m.rows(g.get("data"))[:4]] for g in options if g.get("key") in ("year", "sort")})
    for tid in (88, 67, 99, 50):
        feed = read("/api/dyTag/hand_data", category_id=tid).get("data")
        if isinstance(feed, dict):
            print("HOME", tid, list(feed)[:12])
            for key, group in list(feed.items())[:1]:
                print("HOME", tid, key, len(m.rows(group)), sample(m.rows(group)))
                if m.rows(group):
                    print("HOME fields", list(m.rows(group)[0])[:22])
    for tid in ("1", "2", "3", "4", "50", "67"):
        path = "/api/crumb/shortList" if tid == "67" else "/api/crumb/list"
        args = dict(fcate_pid=tid, category_id="", area="", year="", type="", sort="", page=1, limit=15)
        result = read(path, **args)
        items = m.rows(result.get("data"))
        print("LIST", tid, list(result), result.get("total"), len(items), sample(items))
        if tid == "1":
            if items:
                print("LIST fields", list(items[0]), items[0].get("years"), items[0].get("year"))
            for year in ("162", "2027"):
                args.update(year=year, sort="hot")
                data = m.rows(read(path, **args).get("data"))
                print("YEAR", year, len(data), sample(data), data[0].get("year") if data else None)
        if tid == "67" and not items:
            for params in [dict(fcate_pid=tid, category_id=0, sort="hot", page=1, limit=15),
                           dict(fcate_pid=tid, category_id=70, sort="update", page=1, limit=15)]:
                print("LIST short", params["category_id"], sample(m.rows(read(path, **params).get("data"))))
    for key in ("2027", "复仇者联盟6"):
        hits = m.rows(read("/api/v2/search/videoV2", key=key, page=1).get("data"))
        print("YEAR search", sample(hits), [v.get("year") or v.get("years") for v in hits[:4]])
        if hits:
            detail = read("/api/video/detailv2", id=hits[0].get("id")).get("data") or {}
            print("YEAR detail", detail.get("year"), detail.get("years"))
    for sort in ("update", "hot", "rating"):
        page = s.categoryContent("1", 1, True, {"sort": sort})
        print("CATALOG", sort, page.get("total"), page["pagecount"], len(page["list"]),
              [v["vod_name"][:20] for v in page["list"][:4]])

inspect_catalog()
catalog = s.categoryContent("1", 1, True, {"sort":"hot"})
items = catalog.get("list", [])
report("CATEGORY", bool(items), "count=" + str(len(items)))
shorts = s.categoryContent("67", 1, True, {})
report("SHORT_CATEGORY", bool(shorts.get("list")), "count=" + str(len(shorts.get("list", []))))
search = s.searchContent("大闹天宫", False, 1)
found = search.get("list", [])
report("SEARCH", bool(found), "count=" + str(len(found)))
candidates = found or items
report("POSTER_FIELDS", any(v.get("vod_pic") for v in candidates))
if candidates:
    detail = s.detailContent([candidates[0]["vod_id"]]).get("list", [])
else:
    detail = []
report("DETAIL", bool(detail))
vod = detail[0] if detail else {}
play = vod.get("vod_play_url", "")
report("PLAY_LINES", bool(play))
# Inspect a returned HLS manifest (not segments) or MP4 response headers.
# Limit attempts and bytes. Do not save or log stream URLs.
valid = False
attempts = 0
for line in play.split("$$$"):
    for item in line.split("#")[:1]:
        name, sep, url = item.partition("$")
        if not sep or attempts >= 3:
            continue
        attempts += 1
        try:
            result = s.playerContent("", url)
            headers = result.get("header", {})
            if ".m3u8" in url.lower():
                with requests.get(url, headers=headers, timeout=(5, 8), stream=True) as response:
                    first = next(response.iter_content(1024), b"")
                    ok = response.status_code == 200 and b"#EXTM3U" in first
                    print("HLS_HTTP", response.status_code, "manifest=", ok, flush=True)
            else:
                with requests.get(url, headers={**headers, "Range":"bytes=0-0"}, timeout=(5, 8), stream=True) as response:
                    content = response.headers.get("Content-Type", "").lower()
                    ok = response.status_code in (200, 206) and ("video/" in content or "octet-stream" in content)
                    print("MEDIA_HTTP", response.status_code, "media_type=", ok, flush=True)
            if ok:
                valid = True
                break
        except requests.RequestException as err:
            print("MEDIA_REQUEST", type(err).__name__, flush=True)
    if valid:
        break
report("STREAM_HTTP", valid)
sys.exit(1 if failed else 0)
