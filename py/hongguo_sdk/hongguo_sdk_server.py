#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Standalone Hongguo SDK playback & CENC decryption HTTP server for webhtv.

Uses the extracted phone_account SDK modules (resolve_cli.py) + CENC AES-128-CTR
decryption so Android webhtv can play all episodes at 1080P/720P/540P/360P.

Usage:
    pip install -r requirements.txt
    python3 hongguo_sdk_server.py --host 0.0.0.0 --port 8788
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

from resolve_cli import resolve as sdk_resolve  # noqa: E402
from 红果短剧_webhtv import (  # noqa: E402
    _quality_label,
    decrypt_partial,
    decrypt_spade_url,
    derive_content_key,
    prepare_cenc_header,
)

CACHE_DIR = ROOT / ".sdk_cache"
SEG_SIZE = 1024 * 1024
_STREAM_CACHE = {}
_CACHE_LOCK = threading.Lock()


def _clean_url(val: str) -> str:
    return str(val or "").replace("\\/", "/").replace("\\u0026", "&").replace("&amp;", "&").strip()


def _resolve_stream(vid: str, quality: str = "") -> dict:
    key = f"{vid}|{quality.upper() or 'AUTO'}"
    with _CACHE_LOCK:
        cached = _STREAM_CACHE.get(key)
        if cached and time.time() - cached["ts"] < 300:
            return cached

    model, ua = sdk_resolve(vid, CACHE_DIR)
    seed_b64 = model.get("key_seed") or ""
    seed = base64.b64decode(seed_b64) if seed_b64 else b""
    vlist = model.get("video_list") or {}
    items = list(vlist.values()) if isinstance(vlist, dict) else list(vlist)
    items.sort(key=lambda x: int(x.get("vheight") or 0), reverse=True)

    candidates = []
    for item in items:
        raw_url = _clean_url(item.get("main_url") or item.get("backup_url_1") or item.get("backup_url"))
        if not raw_url:
            continue
        url = decrypt_spade_url(raw_url, seed) if seed else raw_url
        spade_a = item.get("spade_a") or (item.get("encrypt_info") or {}).get("spade_a")
        cenc_key = derive_content_key(spade_a) if spade_a else None
        codec = "hevc" if "hevc" in str(item.get("codec_type") or "").lower() else "h264"
        candidates.append({
            "url": url,
            "key": cenc_key,
            "codec": codec,
            "ua": ua,
            "quality": _quality_label(item),
            "height": int(item.get("vheight") or 0),
            "ts": time.time(),
            "lock": threading.Lock(),
        })

    if not candidates:
        raise RuntimeError("no playable stream in SDK video_model")

    selected = candidates[0]
    if quality:
        for cand in candidates:
            if cand["quality"].upper() == quality.upper():
                selected = cand
                break

    with _CACHE_LOCK:
        _STREAM_CACHE[key] = selected
    return selected


def _prepare_header(stream: dict):
    with stream["lock"]:
        if "prepared" in stream:
            return stream["prepared"]
        r = requests.get(
            stream["url"],
            headers={"User-Agent": stream["ua"], "Range": f"bytes=0-{256 * 1024 - 1}"},
            timeout=15,
        )
        head = r.content
        cr = r.headers.get("Content-Range", "")
        m = re.search(r"/(\d+)$", cr)
        total = int(m.group(1)) if m else int(r.headers.get("Content-Length") or len(head))
        ftyp_sz = struct.unpack_from(">I", head, 0)[0]
        moov_sz = struct.unpack_from(">I", head, ftyp_sz)[0]
        moov_end = ftyp_sz + moov_sz
        if moov_end > len(head):
            extra = requests.get(
                stream["url"],
                headers={"User-Agent": stream["ua"], "Range": f"bytes={len(head)}-{moov_end - 1}"},
                timeout=15,
            ).content
            head += extra
        hdr_bytes, samples = prepare_cenc_header(head[:moov_end], stream["key"], stream["codec"])
        stream["prepared"] = (total, hdr_bytes, samples)
        return stream["prepared"]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/health":
            return self._send_json(200, {"ok": True, "service": "hongguo-sdk-server"})

        vid = (qs.get("vid") or [""])[0].strip()
        quality = (qs.get("quality") or [""])[0].strip()
        if not re.fullmatch(r"\d+", vid):
            return self._send_json(400, {"ok": False, "error": "invalid vid"})

        if parsed.path == "/api/resolve":
            try:
                st = _resolve_stream(vid, quality)
                return self._send_json(200, {
                    "ok": True, "quality": st["quality"], "codec": st["codec"],
                    "url": st["url"], "encrypted": bool(st["key"]),
                })
            except Exception as exc:
                return self._send_json(502, {"ok": False, "error": str(exc)})

        if parsed.path == "/api/play":
            try:
                st = _resolve_stream(vid, quality)
                total, hdr_bytes, samples = _prepare_header(st)
                rng = self.headers.get("Range") or ""
                m = re.match(r"bytes=(\d*)-(\d*)", rng, re.I)
                if m:
                    start = int(m.group(1)) if m.group(1) else max(0, total - int(m.group(2) or SEG_SIZE))
                    end = int(m.group(2)) if m.group(2) else min(start + SEG_SIZE - 1, total - 1)
                    status = 206
                else:
                    start, end = 0, min(SEG_SIZE - 1, total - 1)
                    status = 206
                end = min(end, start + SEG_SIZE - 1, total - 1)

                seg = requests.get(
                    st["url"],
                    headers={"User-Agent": st["ua"], "Range": f"bytes={start}-{end}"},
                    timeout=20,
                ).content
                dec = decrypt_partial(seg, start, st["key"], hdr_bytes, samples)
                self.send_response(status)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Content-Length", str(len(dec)))
                self.end_headers()
                self.wfile.write(dec)
            except Exception as exc:
                return self._send_json(502, {"ok": False, "error": str(exc)})
            return

        self._send_json(404, {"ok": False, "error": "not found"})

    def log_message(self, fmt, *args):
        return


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Hongguo SDK server listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
