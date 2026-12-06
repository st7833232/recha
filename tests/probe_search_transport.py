"""Report transport metadata only. Never save HTML, images, result titles or media."""
import importlib.util
import json
import socket
from pathlib import Path
from urllib.parse import urlsplit, urlencode, parse_qs
import requests

source = Path(__file__).resolve().parents[1] / "py" / "黄色仓库动态版.py"
spec = importlib.util.spec_from_file_location("source_under_test", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def emit(**data):
    print(json.dumps(data, ensure_ascii=True), flush=True)

def check(origin):
    host = urlsplit(origin).hostname
    try:
        socket.getaddrinfo(host, 443 if origin.startswith("https:") else 80)
        emit(host=host, dns="ok")
    except OSError as exc:
        emit(host=host, dns="failed", error=type(exc).__name__)
        return
    # A synthetic no-match value tests whether query arguments survive redirects;
    # no content is extracted or printed.
    try:
        with requests.Session() as session:
            response = session.get(origin + "/", params={"diagnostic": "webhtv-test-000"},
                                   timeout=(5, 10), allow_redirects=True, stream=True)
            try:
                final = urlsplit(response.url)
                emit(host=host, status=response.status_code,
                     final_host=final.hostname,
                     redirect_statuses=[r.status_code for r in response.history],
                     query_preserved="diagnostic=" in final.query,
                     content_type=response.headers.get("Content-Type", "").split(";")[0],
                     content_length=response.headers.get("Content-Length"))
            finally:
                response.close()
    except requests.RequestException as exc:
        emit(host=host, error=type(exc).__name__)

def probe_search(key="webhtv-diagnostic-7f9d24a", primary_only=False):
    # Compare the reported query to an artificial no-match control.
    # Record only transport and parser metadata, never response bodies or titles.
    spider = module.Spider.__new__(module.Spider)
    spider._debug = False
    origin = module.Spider.HOSTS[0].rstrip("/")
    spider.host = origin
    mobile = "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    params = urlencode({"search2": "ndafeoafa", "search": key})
    endpoints = [
        ("primary", "https://hsck4.26img.com/?" + params),
        ("configured_origin", origin + "/?" + params),
        ("existing_fallback", origin + "/vodsearch/" + key + "-------------1---.html"),
    ]
    for name, url in endpoints[:1] if primary_only else endpoints:
        try:
            headers = spider._get_headers(origin + "/")
            headers["User-Agent"] = mobile
            with requests.Session() as session:
                response = session.get(url, headers=headers, timeout=(5, 10), stream=True)
                with response:
                    final = urlsplit(response.url)
                    initial = urlsplit(url)
                    metadata = dict(probe=name, query_kind="control" if key.startswith("webhtv-diagnostic") else "simplified" if key == "风流" else "traditional", status=response.status_code,
                                    redirect_statuses=[r.status_code for r in response.history],
                                    host_changed=final.netloc != initial.netloc,
                                    query_preserved=parse_qs(final.query).get("search") == [key],
                                    path_preserved=final.path == initial.path,
                                    content_type=response.headers.get("Content-Type", "").split(";")[0])
                    # Bound the response. Do not fetch secondary resources.
                    body = bytearray()
                    for chunk in response.iter_content(chunk_size=16384):
                        body.extend(chunk)
                        if len(body) > 2_000_000:
                            break
                    metadata["bytes_read"] = len(body)
                    if len(body) > 2_000_000:
                        metadata["parser_state"] = "body_limit"
                    elif response.status_code != 200:
                        metadata["parser_state"] = "http_error"
                    elif len(body) < 1000:
                        metadata["parser_state"] = "short_response"
                    else:
                        html = body.decode("utf-8", errors="replace")
                        found, items = spider._parse_search_list(html, response.url)
                        metadata["parser_state"] = "list_scope" if found else "no_list_scope"
                        metadata["parsed_count"] = len(items)
                        metadata["matching_count"] = len(spider._matching_search_items(items, key))
                        from html.parser import HTMLParser
                        class Structure(HTMLParser):
                            def __init__(self):
                                super().__init__()
                                self.detail_links = 0
                                self.titled_links = 0
                            def handle_starttag(self, tag, attrs):
                                if tag != "a": return
                                attrs = dict(attrs)
                                href = attrs.get("href") or ""
                                if any(part in href for part in ("/voddetail/", "/vodplay/", "/v5/")):
                                    self.detail_links += 1
                                    self.titled_links += bool(attrs.get("title"))
                        structure = Structure()
                        structure.feed(html)
                        metadata["detail_links"] = structure.detail_links
                        metadata["titled_links"] = structure.titled_links
                    emit(**metadata)
        except requests.RequestException as exc:
            emit(probe=name, error=type(exc).__name__)
        except Exception as exc:
            emit(probe=name, parser_error=type(exc).__name__)

if __name__ == "__main__":
    for origin in list(dict.fromkeys(module.Spider.HOSTS))[:6]:
        check(origin.rstrip("/"))

    probe_search()
    probe_search("风流", primary_only=True)
    probe_search("風流", primary_only=True)
