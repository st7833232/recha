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


def summary(page):
    return "count=%d first=%s" % (len(page["list"]), [v["vod_name"][:24] for v in page["list"][:4]])


for tid in ("88", "99", "0", "2", "3", "4", "50"):
    page = s.categoryContent(tid, 1, True, {})
    report("CATALOG_" + tid, bool(page["list"]), summary(page))

catalog = s.categoryContent("1", 1, True, {})
items = catalog["list"]
report("CATEGORY", bool(items), summary(catalog))
second = s.categoryContent("1", 2, True, {})
first_ids = [v["vod_id"] for v in items]
next_ids = [v["vod_id"] for v in second["list"]]
report("PAGE_TWO", catalog["pagecount"] >= 2 and bool(next_ids) and first_ids != next_ids, summary(second))
year = s.categoryContent("1", 1, True, {"year": "2027"})
if year.get("msg") and "2027" in year["msg"]:
    print("YEAR_2027 PENDING", year["msg"], flush=True)
else:
    report("YEAR_2027", "msg" not in year and (not year["list"] or year["list"] != items), summary(year))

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
