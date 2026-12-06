"""Report transport metadata only. Never save HTML, images, result titles or media."""
import importlib.util
import json
import socket
from pathlib import Path
from urllib.parse import urlsplit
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

if __name__ == "__main__":
    for origin in list(dict.fromkeys(module.Spider.HOSTS))[:6]:
        check(origin.rstrip("/"))
