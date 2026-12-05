# -*- coding: utf-8 -*-
"""黃果短劇 / TVBox + WebHTV compatible Python spider (2026-12).

Public catalog and freely reachable HLS only. No account or DRM bypass.
Fixes encrypted CDN thumbnails and offers local/Base64/file cover modes for iOS.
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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urljoin, urlparse, urlsplit, parse_qs

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    sys.path.append('..')
    from base.spider import Spider as BaseSpider


# Pure Python AES-128-CBC fallback for Chaquopy installs without Crypto.
# Encryption keys below are for publicly served thumbnails, NOT HLS DRM keys.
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
        result.extend(a ^ b