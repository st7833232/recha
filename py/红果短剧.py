# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Hongguo Short Drama spider for Android webhtv (Chaquopy) - 2x Speed Anti-Stall Patched."""
from __future__ import annotations

import base64
from collections import OrderedDict
import logging
import gzip
import hashlib
import json
import os
import re
import struct
import threading
import time
import uuid
from urllib.parse import quote, urlencode, urlsplit

import requests
try:
    from Crypto.Cipher import AES
    from Crypto.Util import Counter
except ImportError:
    try:
        from Cryptodome.Cipher import AES
        from Cryptodome.Util import Counter
    except ImportError:
        AES = None
        Counter = None

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    class _BaseSpider:
        def getProxyUrl(self, local=True):
            return "http://127.0.0.1:9978/proxy?do=py"

        def getCache(self, key):
            return None

        def setCache(self, key, value):
            return "failed"


SITE = "https://hongguoduanju.com"
READING_HOST = "https://reading.snssdk.com"
FQ_HOST_B = "https://api5-normal-sinfonlineb.fqnovel.com"
FQ_HOST_A = "https://api5-normal-sinfonlinea.fqnovel.com"
REGISTER_URLS = (
    "https://log.snssdk.com/service/2/device_register/?tt_data=a&cronet_version=8d40f833_2026-03-03&ttnet_version=4.2.243.31-douyin&use_store_region_cookie=1",
    "https://log5-applog-lf.fqnovel.com/service/2/device_register/?tt_data=a&cronet_version=8d40f833_2026-03-03&ttnet_version=4.2.243.31-douyin&use_store_region_cookie=1",
)

WEB_UA = "Mozilla/5.0 (Linux; Android 13; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
REGISTER_UA = "com.phoenix.read/74532 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3)"
V5_UA = "com.phoenix.read/74332 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:8d40f833 2026-03-03 QuicVersion:21ac1950 2025-11-18)"

REGISTER_SALT = bytes.fromhex(
    "4dd4c2e6b83162090e52b3c7a6733ba41cb2462b829ab58a196b39db57177524"
    "f49baf7f08e8d68d26a72e37c1a95a2f1f05a51892aef2949732b62a38aadd58"
)
V5_MAGIC = bytes.fromhex("2d4b4fca49750d433fb5ae2c226dcc56")
V5_SIGN_KEY = bytes.fromhex("b23c2a470a20d105dc3f8c4438f8272ed46d6c89ffdcdedd5108698d26e9489d")
V5_SBOX = bytes.fromhex(
    "53290fe9e51f316f90f74a7e034d367784ab49237cd0135cdc632c322fd3be0e"
    "2624a417ecd9151a7ff64f60730a87f9445ec6ada2f865d22b696c4188f24c0d"
    "f37b75510b939f6bc2fe6883e68bc8c722181ba0bdb08c9871b50c9a16b46eea"
    "8eed20ba4b8a14e0fcf1468dbbef05a93e5a9d7dcf06898635c1fd99f5de287a"
    "80c594daaab19b6279fbd75070cb52eb2555c456e39e7839853874e2f0013ac0"
    "b64742d8ca10e4b79c955de8b843ce4ed464a6a72ed508091c92e7b3eedd1e1d"
    "d12afac321618fa3d65f9167c982f43d66a53c6a1997585b346dbf9672ff37cd"
    "bc073b2dae11453304df00815476b2a13fccdb30b957a8acafe1274002485912"
    "38922563e36406d37a24100b7902a028044e218453c2a399199c9d13dc40c55b"
    "a67e502273850ebdc1a2e2188b8f2d9e3cb909b8c46a2a9f4a6dd93007eafa65"
    "b7b3a881aa908cc74f0ad76bbbb58617c37012ca05a469fd44e62eecf1e4272c"
    "e860c0ae5eadf99b20d8f0234174006f3f110d7657d01645d4eff8f71471cbf"
    "e1cb2f52648727bf3c9de55153e031b4d61757db63dbf7782eeafe9018a88913"
    "62fb14759ac32bab03b349aeb5a377c5156be4c8dfbe13a684bda39cf836697c"
    "894545fe0f2491acea9fc6252f4ff1e0fe72bd2df6e67a7f635e5bcc6d1a5dd9"
    "51d89960887a18eb40c785cdb1f80ed42299333ab98cdd67f316cd54346585dc"
    "cd759fb722789b08807cc0fda293f7e5e1819bb0353517020b31d3d00374952b"
    "ea2c421e862040a9ec892a05b266b7a0d0cc316f483b81af39715657ffe32ad8"
    "de0c13077646035236ee5363e5f900e9a7cf850a81cd9960b6df73317226f99e"
    "aa6fff15cec34acb98246639b918ab2851466a7cdfc4ad1b52c2ae95a58d3734"
    "e47ddd5b7560193f644ef9c408b7dee39b4d6aabf4de761e3252d4c7ba384318"
    "7745d55e6a5db05d42b45caed43c0c5d0b64bfa9d94a4a9d8f2f0e1a108dcfd2"
    "88fd2bc1fc7bd675412138169cb09249875ba3b68cfb11180afae104fc978957"
    "1c6dfce02413886796ae21e3c488cc21b9f423a066c2eabf98e2fdeeb5776e4f"
    "5d09a515ba58cbbab3e37b09fd4f6d9244df80512e84cd7956be301cf64f1429"
    "d58577cc241f3a2c655144f81aaf95a4e108da894b38970561ae9002619fbbac"
    "91fa922ed202bfc62cb08e0de2a7f3631435f8b47c8a3c563b4db4071ce74c46"
    "da6fa696a9e282d1e825d663b93bfd56c48dce1884bb10fccea063929f746443"
    "fd830a4232e53da21a1f2d1bdfebc3a02c10a1b8ad31d04fd616590d272ac737"
    "e98eb33af60528716bee78ec0ee8699031177277d9cff32542c67caf5f445916"
    "81335ae0e178f3409a7803db83892dde5b9b7f0c750e24aef077badd678a09b8"
    "50b84ec1597e4963cb5e675df1c0d6fb618496ecd76c35c798325590c2fb27a5e"
)
V5_HASH_TABLE = [
    0xebb64faf, 0x07aadcc2, 0xcf3187bf, 0xe01138ff, 0x6d0bfcff, 0x5a30a3be, 0xb41ad638, 0x34180eb8,
    0xf233eb6f, 0xb1a584cc, 0xccc30dc7, 0x47d1db51, 0xd55653de, 0x70a84fa1, 0x57473c12, 0xf76f0288,
    0x2c077f0a, 0xda0dcad0, 0xfbb86f6c, 0xfdc4cf00, 0x688a020d, 0xe676c6a6, 0x8cd6338b, 0x1a3c8d0e,
    0xcce8b06b, 0x6ad0ed0b, 0xa0522717, 0xdc71ac83, 0x2285db71, 0xd5b4dda6, 0x736f8650, 0x6560306c,
    0x617ce2a6, 0xe423417e, 0x0a40e143, 0x544e4032, 0x88dffb2a, 0x716c1ae0, 0x4c467a88, 0x05b23bb3,
    0xe1d0b866, 0xbaa3dcb8, 0xae3374d3, 0xc3381a50, 0x1702f75b, 0xfe6da368, 0xf0b4cf48, 0x4e0ffbb8,
    0x72aad10d, 0x26c53a3d, 0xf2bce0f6, 0xb4557581, 0x4a257fdd, 0x8c3182a2, 0xab0b3b86, 0x3d5dfb14,
    0x4f103634, 0xd37b52d7, 0x444eff16, 0xeb0a33d1, 0x6ca86f6e, 0x00284ba7, 0x08387cfa, 0x5fb37586,
]

CONTENT_TYPES = [
    ("real-drama", "真人劇"),
    ("comic-drama", "漫劇"),
    ("ai-drama", "AI劇"),
    ("rank:hot-drama", "熱播榜"),
    ("rank:hot-real-drama", "真人榜"),
    ("rank:hot-comic-drama", "漫劇榜"),
    ("rank:new-ai-drama", "AI新劇榜"),
    ("rank:new-drama", "新劇榜"),
]

CATEGORY_FILTERS = [
    {"key": "background", "name": "背景", "value": [
        {"n": "全部", "v": ""}, {"n": "現代", "v": "cate_757"}, {"n": "都市", "v": "cate_1"},
        {"n": "古代", "v": "cate_758"}, {"n": "年代", "v": "cate_79"}, {"n": "架空", "v": "cate_452"},
        {"n": "職場", "v": "cate_127"}, {"n": "民國", "v": "cate_390"}, {"n": "校園", "v": "cate_4"},
    ]},
    {"key": "topic", "name": "主題", "value": [
        {"n": "全部", "v": ""}, {"n": "現言", "v": "cate_1021"}, {"n": "腦洞", "v": "cate_262"},
        {"n": "奇幻", "v": "cate_1020"}, {"n": "玄幻", "v": "cate_1019"}, {"n": "古言", "v": "cate_439"},
        {"n": "戰神", "v": "cate_1038"}, {"n": "懸疑", "v": "cate_165"}, {"n": "喜劇", "v": "cate_303"},
    ]},
    {"key": "gender", "name": "受眾", "value": [
        {"n": "全部", "v": ""}, {"n": "男頻", "v": "1"}, {"n": "女頻", "v": "0"},
    ]},
    {"key": "sort_type", "name": "排序", "value": [
        {"n": "最熱", "v": "1"}, {"n": "最新", "v": "2"},
    ]},
]

# 【針對 2 倍速觀看優化】起播秒開 (2MB) + 第二段直接拉完整集 (16MB)
SEG_SIZE = 16 * 1024 * 1024          # 後續單次直接給足 16MB（完整涵蓋整集 1 分鐘短劇）
INITIAL_RANGE_SIZE = 512 * 1024      # 讀取 MP4 moov 標頭的初始範圍
STARTUP_SEG_SIZE = 2 * 1024 * 1024   # 首段 2MB，確保 2 倍速下也能秒開且不抽乾
WARM_SEG_SIZE = 16 * 1024 * 1024
READ_AHEAD_SIZE = 8 * 1024 * 1024
READ_AHEAD_TTL = 25.0
READ_AHEAD_TIMEOUT = 6.0
READ_AHEAD_MIN_SEQUENTIAL = 999      # 停用背景併發預讀，避免 2 倍速請求撞車與 CDN 限流
PERF_REVISION = "anti-stall-2x-v5"
HTTP_SESSION_IDLE_LIMIT = 45.0
PERF_SAMPLE_LIMIT = 40
HTTP_CONNECT_LIMIT = 5.0
DETAIL_HTTP_BUDGET = 30.0
PLAYBACK_HTTP_BUDGET = 25.0
PUBLIC_CACHE_LIMIT = 16
PUBLIC_CACHE_MAX_BYTES = 512 * 1024
PUBLIC_CACHE_MAX_AGE = 30.0
_LOG = logging.getLogger("hongguo.playback")
DEFAULT_QUALITIES = ("1080P", "720P", "540P", "480P", "360P")


def _item_dim(item: dict) -> int:
    meta = item.get("video_meta") or {}
    w = int(meta.get("vwidth") or item.get("vwidth") or 0)
    h = int(meta.get("vheight") or item.get("vheight") or 0)
    return min(w, h) if (w > 0 and h > 0) else (h or w)


def _quality_label(item: dict) -> str:
    meta = item.get("video_meta") or {}
    dim = _item_dim(item)
    if dim >= 1080:
        return "1080P"
    if dim >= 720:
        return "720P"
    if dim >= 540:
        return "540P"
    if dim >= 480:
        return "480P"
    if dim >= 360:
        return "360P"
    if dim > 0:
        return f"{dim}P"
    d = str(meta.get("definition") or item.get("definition") or "").upper()
    m = re.search(r"(\d{3,4})P?", d)
    return f"{m.group(1)}P" if m else "自動"


def _quality_score(label: str) -> int:
    m = re.search(r"(\d{3,4})", str(label or ""))
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------------------
# SM3 & V5 Signing
# ---------------------------------------------------------------------------

def _rol32(val: int, n: int) -> int:
    n &= 31
    val &= 0xFFFFFFFF
    return ((val << n) | (val >> (32 - n))) & 0xFFFFFFFF


def _ror32(val: int, n: int) -> int:
    return _rol32(val, -n)


def _ror64(val: int, n: int) -> int:
    n &= 63
    val &= 0xFFFFFFFFFFFFFFFF
    return ((val >> n) | (val << (64 - n))) & 0xFFFFFFFFFFFFFFFF


def _sm3(data: bytes) -> bytes:
    msg = bytearray(data)
    bit_len = len(msg) * 8
    msg.append(0x80)
    while (len(msg) + 8) % 64 != 0:
        msg.append(0)
    msg.extend(struct.pack(">Q", bit_len))

    state = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
             0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]
    for offset in range(0, len(msg), 64):
        w = list(struct.unpack(">16I", msg[offset:offset + 64])) + [0] * 52
        for i in range(16, 68):
            x = w[i - 16] ^ w[i - 9] ^ _rol32(w[i - 3], 15)
            w[i] = x ^ _rol32(x, 15) ^ _rol32(x, 23) ^ _rol32(w[i - 13], 7) ^ w[i - 6]
        a, b, c, d, e, f, g, h = state
        for i in range(64):
            t_j = 0x79CC4519 if i < 16 else 0x7A879D8A
            a12 = _rol32(a, 12)
            s1 = _rol32((a12 + e + _rol32(t_j, i)) & 0xFFFFFFFF, 7)
            s2 = s1 ^ a12
            ff = (a ^ b ^ c) if i < 16 else ((a & b) | (a & c) | (b & c))
            gg = (e ^ f ^ g) if i < 16 else ((e & f) | ((~e & 0xFFFFFFFF) & g))
            t1 = (ff + d + s2 + (w[i] ^ w[i + 4])) & 0xFFFFFFFF
            t2 = (gg + h + s1 + w[i]) & 0xFFFFFFFF
            d, c, b, a = c, _rol32(b, 9), a, t1
            h, g, f = g, _rol32(f, 19), e
            e = t2 ^ _rol32(t2, 9) ^ _rol32(t2, 17)
        for idx, val in enumerate((a, b, c, d, e, f, g, h)):
            state[idx] ^= val
    return struct.pack(">8I", *state)


def _varint(val: int) -> bytes:
    out = bytearray()
    while val > 127:
        out.append((val & 127) | 128)
        val >>= 7
    out.append(val)
    return bytes(out)


def _proto(fields) -> bytes:
    parts = []
    for tag, val, ftype in fields:
        if ftype == "sint":
            n = int(val)
            zz = (-n * 2 - 1) if n < 0 else (n * 2)
            parts.append(_varint(tag * 8) + _varint(zz))
        elif ftype == "float":
            parts.append(_varint(tag * 8 + 5) + struct.pack("<f", float(val)))
        elif ftype == "empty":
            parts.append(_varint(tag * 8 + 2) + b"\x00")
        else:
            b = val if isinstance(val, (bytes, bytearray)) else str(val).encode("utf-8")
            if b:
                parts.append(_varint(tag * 8 + 2) + _varint(len(b)) + b)
    return b"".join(parts)


def _get_iv(initial: int, data: bytes) -> int:
    val = initial & 0xFFFFFFFF
    for i, byte in enumerate(data):
        if (i & 1) == 0:
            val = ((val >> 4) ^ val ^ ((val << 6) & 0xFFFFFFFF) ^ byte) & 0xFFFFFFFF
        else:
            val = (~((val >> 7) ^ val ^ (byte | ((val << 12) & 0xFFFFFFFF)))) & 0xFFFFFFFF
    return val


def _v5_branch(q_hash: bytes, b_hash: bytes, ts: int) -> int:
    return _get_iv(_get_iv(_get_iv(0x20230928, q_hash), b_hash), struct.pack("<I", ts & 0xFFFFFFFF)) & 15


def _sum_md5(data: bytes) -> int:
    chk = 0x20220420
    for i in range(12):
        tmp = ((chk >> (3 if (i & 1) == 0 else 5)) ^ chk) & 0xFFFFFFFF
        if (i & 1) == 0:
            part = data[i] ^ ((chk << 7) & 0xFFFFFFFF)
        else:
            part = (~(data[i] | ((chk << 11) & 0xFFFFFFFF))) & 0xFFFFFFFF
        chk = (part ^ tmp) & 0xFFFFFFFF
    return ((chk | 4) ^ 0x1000000) & 0xFFFFFFFF


def _xor_bytes(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _hash_f13(q_hash: bytes, b_hash: bytes, ts: int) -> bytes:
    seed = 0x9D4A97C2
    count = (seed + ts) & 0xFFFFFFFF
    table = [_ror32(v, count + 1) for v in V5_HASH_TABLE]
    shift = (count + 2) & 7
    pad = bytes((((v | (v << 8)) >> shift) & 255) for v in (0xFA, 0x45, 0x61, 0xD7))
    data = q_hash + b_hash + struct.pack("<I", ts & 0xFFFFFFFF) + pad + bytes.fromhex("00000000000001a0")
    sched = list(struct.unpack(f">{len(data) // 4}I", data))
    for i in range(112):
        x, y = sched[i + 1], sched[i + 14]
        sched.append((
            sched[i] + sched[i + 9]
            + (_rol32(x, 14) ^ _rol32(x, 25) ^ (x >> 3))
            + (_rol32(y, 13) ^ _rol32(y, 15) ^ (y >> 10))
        ) & 0xFFFFFFFF)
    initial = [_ror32(v, count) for v in (
        0x7ABA4FC8, 0x67166507, 0x6403FA00, 0x340F512F, 984304912, 3005047866, 2874125293, 2152413264
    )]
    state = list(initial)
    for i in range(96):
        base = seed + i
        n1 = ((state[4] ^ state[0]) & state[1]) ^ state[4]
        n2 = _rol32(state[1], 26) ^ _rol32(state[1], 21) ^ _rol32(state[1], 7)
        n4 = (sched[base & 127] + n1 + n2 + table[base & 63] + state[6]) & 0xFFFFFFFF
        n5 = _rol32(state[3], 30) ^ _rol32(state[3], 19) ^ _rol32(state[3], 10)
        n6 = (state[3] & state[5]) | ((state[3] | state[5]) & state[2])
        old = state[7]
        state = [state[7]] + state[:7]
        state[7] = (n5 + n6 + n4) & 0xFFFFFFFF
        state[0] = (old + n4) & 0xFFFFFFFF
    output = b"".join(struct.pack(">I", (state[i] + initial[i]) & 0xFFFFFFFF) for i in range(8))
    folded = _xor_bytes(output[:16], output[16:])
    return folded + struct.pack("<I", _sum_md5(folded) | 0x20)


class _CarrierV5:
    def __init__(self, key: bytes, ts: int):
        word = ts & 3
        self.box = V5_SBOX[word * 256:(word + 1) * 256]
        self.con = ([2, 0, 3, 1], [1, 3, 2, 0], [3, 2, 1, 0], [2, 3, 1, 0])[word]
        self.order = (
            [0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11],
            [0, 9, 14, 11, 4, 13, 2, 3, 8, 1, 6, 15, 12, 5, 10, 7],
            [0, 9, 14, 3, 4, 13, 2, 15, 8, 1, 6, 11, 12, 5, 10, 7],
            [0, 9, 14, 15, 4, 13, 2, 3, 8, 1, 6, 11, 12, 5, 10, 7],
        )[word]
        initial = (0xBBB5DE72, 0xD4638D5B, 0x92A5F73B, 0x89F8A1C9)[word]
        expanded = bytearray(_xor_bytes(struct.pack("<I", initial) * 4, key) + b"\x00" * 32)
        rounds = 8
        for i in range(4, 12):
            at = 4 * (i - 1)
            a, b, c, d = expanded[at], expanded[at + 1], expanded[at + 2], expanded[at + 3]
            if (i & 3) == 0:
                temp = ((initial >> (rounds & 24)) ^ self.box[b]) & 255
                b, c, d, a = self.box[c], self.box[d], self.box[a], temp
            rounds += 2
            expanded[at + 4] = a ^ expanded[at - 12]
            expanded[at + 5] = b ^ expanded[at - 11]
            expanded[at + 6] = c ^ expanded[at - 10]
            expanded[at + 7] = d ^ expanded[at - 9]
        self.keys = [bytes(expanded[i * 4:i * 4 + 4]) for i in range(12)]

    def _block(self, value: bytes) -> bytes:
        rows = [list(value[i * 4:i * 4 + 4]) for i in range(4)]

        def add(off: int):
            for i in range(4):
                for j in range(4):
                    rows[i][j] ^= self.keys[off + i][self.con[j]]

        add(0)
        for rnd in (1, 2):
            before = [[self.box[v] for v in row] for row in rows]
            flat = [v for idx in self.con for v in before[idx]]
            rows = [[flat[at] for at in self.order[i * 4:i * 4 + 4]] for i in range(4)]
            if rnd == 1:
                rows = [[row[at] for at in self.con] for row in rows]
                for i in range(4):
                    t = rows[0][i] ^ rows[1][i] ^ rows[2][i] ^ rows[3][i]
                    u = rows[0][i]
                    for r_idx, nxt in ((0, rows[0][i] ^ rows[1][i]), (1, rows[1][i] ^ rows[2][i]),
                                       (2, rows[2][i] ^ rows[3][i]), (3, rows[3][i] ^ u)):
                        xt = ((nxt << 1) ^ (0x1B if (nxt & 128) else 0)) & 255
                        rows[r_idx][i] ^= t ^ xt
            add(rnd * 4)
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= self.keys[4 + i][j]
        return bytes(v for row in rows for v in row)

    def encrypt(self, source: bytes, iv: bytes) -> bytes:
        wire = (6, 5, 3, 4, 2, 7, 1, 0)
        compact = (1, 7, 3, 6, 2, 0, 4, 5)
        pt = bytearray(32)
        for i in range(31):
            for j in range(8):
                pt[i] |= ((source[i * 8 + j] >> wire[j]) & 1) << compact[j]
        pt[31] = 1
        first = self._block(_xor_bytes(bytes(pt[:16]), iv))
        key = first + self._block(_xor_bytes(bytes(pt[16:]), first))
        out = bytearray(source)
        for i in range(31):
            for j in range(8):
                at = i * 8 + j
                out[at] = (out[at] & ~(1 << wire[j])) | (((key[i] >> compact[j]) & 1) << wire[j])
        return bytes(key[31:]) + bytes(out)


def _xmxor(data: bytes, key: bytes) -> bytes:
    n = len(data)
    enc = bytearray(n)
    for i in range(n):
        at = (i * 4) & 28
        d0, d1 = key[at], key[at + 1]
        val = (~((((data[i] << 4) | (data[i] >> 4)) & 255) + d0)) ^ d1
        val = (((val & 255) << 3) | ((val & 255) >> 5)) & 255
        enc[n - i - 1] = (~(((val + d1) & 255) ^ d0)) & 255
    last = enc[-1] ^ enc[-2]
    first = enc[0]
    enc[0] = ((~last & 0xFF) + first) & 255
    enc[1] = ((enc[0] ^ enc[-1] ^ 254) + enc[1]) & 255
    enc[2] = (enc[2] + ((last - first) ^ (((enc[1] << 3) | (enc[1] >> 5)) & 255) ^ 2)) & 255
    for i in range(n - 4):
        tmp = (((enc[i + 2] << 3) | (enc[i + 2] >> 5)) & 255) ^ enc[i + 1] ^ (i + 3)
        enc[i + 3] = ((~tmp & 0xFF) + enc[i + 3]) & 255
    enc[-1] ^= enc[-2]
    enc[0] = ((enc[0] ^ enc[1]) + sum(enc[1:])) & 255
    return bytes(enc)


def _helios(ts: int, _rand: bytes = b"") -> str:
    nonce = os.urandom(4)
    ascii_hex = hashlib.md5(nonce + b"8662").hexdigest().encode("ascii")
    words = list(struct.unpack("<4Q", ascii_hex))
    table = [words[0]]
    b0 = words.pop(0)
    b8 = words.pop(0)
    for i in range(34):
        val = ((_ror64(b8, 8) + b0) & 0xFFFFFFFFFFFFFFFF) ^ i
        words.append(val)
        val = (val ^ _ror64(b0, 61)) & 0xFFFFFFFFFFFFFFFF
        table.append(val)
        b0 = val
        b8 = words.pop(0)
    text = f"{ts}-646637794-8662".encode("ascii")
    pad = 16 - (len(text) % 16)
    data = text + bytes([pad]) * pad
    out = bytearray(len(data))
    for at in range(0, len(data), 16):
        a, b = struct.unpack_from("<2Q", data, at)
        for i in range(34):
            b = table[i] ^ ((a + _ror64(b, 8)) & 0xFFFFFFFFFFFFFFFF)
            a = b ^ _ror64(a, 61)
        struct.pack_into("<2Q", out, at, a, b)
    return base64.b64encode(nonce + bytes(out)).decode("ascii")


def _medusa(q_hash: bytes, b_hash: bytes, ts: int, did: str, field21: int, nonce_str: str,
            started_ms: int, values: dict | None = None) -> str:
    f13 = _hash_f13(q_hash, b_hash, ts)
    flags = b"\x00" * 8
    unset_cnt = 694367
    unset_int = -999999
    not_set = "!notset!"

    dev_fields = [(1, 1, "sint"), (3, "8662", "bytes"), (4, did, "bytes")]
    for tag in range(5, 41):
        if tag in (5, 6, 11, 12, 13, 15, 22) or 30 <= tag <= 37:
            dev_fields.append((tag, not_set, "bytes"))
        elif (7 <= tag <= 10) or tag == 14 or (23 <= tag <= 25) or tag in (27, 29, 38):
            dev_fields.append((tag, unset_int, "sint"))
        elif 16 <= tag <= 21:
            dev_fields.append((tag, unset_int, "float"))
        elif tag in (26, 28, 40):
            dev_fields.append((tag, started_ms, "sint"))
    device = _proto(dev_fields)

    env = _proto([
        (6, "v04.10.03.04-bugfix", "bytes"),
        (7, 4321, "sint"),
        (8, "xiaomi_8662_64", "bytes"),
        (12, device, "bytes"),
        (13, b"", "empty"),
        (14, not_set, "bytes"),
        (15, 1234, "sint"),
        (18, ts + 766353820, "sint"),
        (19, ts + 16, "sint"),
        (20, ts - 1072050540, "sint"),
    ])
    counters = _proto([
        (1, unset_cnt, "sint"), (2, unset_cnt, "sint"),
        (3, unset_cnt, "sint"), (5, unset_cnt, "sint"),
    ])
    medusa_json = (
        '{"cmr":16777216,"cmr2":16777216,"un_h":2398682137,"vpn":0,"sts":27,"kd":0,'
        '"fkd":1963693275,"pd":1442983616,"lp":"2|520830913092|521433182354|2078052786776|1081701896",'
        '"fl":"0|0|2523408538|2586339478|997724116|0|0|0|0|606600138","dyn":"","do":0,"tk":true}'
    )
    r1 = struct.unpack("<I", os.urandom(4))[0]
    message = _proto([
        (1, V5_MAGIC, "bytes"), (2, 5, "sint"), (3, r1, "sint"), (4, "8662", "bytes"), (5, did, "bytes"),
        (6, "646637794", "bytes"), (8, "v04.10.03-ml-android", "bytes"),
        (9, 0x040A0300, "sint"), (10, flags, "bytes"), (12, ts, "sint"), (13, f13, "bytes"),
        (14, q_hash[:6], "bytes"), (15, counters, "bytes"),
        (17, ts, "sint"), (20, "none", "bytes"), (21, int(field21), "sint"),
        (23, env, "bytes"), (24, medusa_json, "bytes"),
    ])
    nonce = struct.unpack("<I", os.urandom(4))[0]
    high = (nonce >> 16) & 255
    sm3_hash = _sm3(V5_SIGN_KEY + struct.pack("<I", nonce) + V5_SIGN_KEY)
    seed_val = (~(((high << 11) | (nonce >> 24)) ^ (high >> 5) ^ high)) & 0xFFFFFFFF
    seed = struct.pack("<I", seed_val)
    transformed = bytearray((flags + _xmxor(message, sm3_hash))[::-1])
    for i in range(len(transformed)):
        transformed[i] ^= seed[(~i) & 3]
    check = 0x18000001 | ((q_hash[0] & 63) << 14) | ((f13[0] & 63) << 8)
    r2 = struct.unpack("<I", os.urandom(4))[0]
    packed = bytes([0xCA]) + struct.pack("<II", r2, check) + bytes(transformed) + bytes([(nonce >> 16) & 255, (nonce >> 24) & 255])
    encrypted = _CarrierV5(hashlib.md5(V5_SIGN_KEY[:16]).digest(), ts).encrypt(packed, hashlib.md5(V5_SIGN_KEY[16:]).digest())
    prefix = bytearray(struct.pack("<I", 5) + V5_MAGIC)
    t_bytes = struct.pack("<I", ts & 0xFFFFFFFF)
    for i in range(len(prefix)):
        prefix[i] ^= t_bytes[i & 3]
    return base64.b64encode(bytes(prefix) + bytes([nonce & 255, (nonce >> 8) & 255, 0, 1]) + encrypted).decode("ascii")


def sign_v5(base: str, values: dict, body: bytes | None, now_ms: int, field21: int = 369,
            nonce: str = "", started_ms: int = 0):
    ts = int(now_ms // 1000)
    b_hash = hashlib.md5(body).digest() if body is not None else b"\x00" * 16
    for offset in range(1024):
        ticket = now_ms + offset
        vals = {**values, "_rticket": str(ticket)}
        query = urlencode(vals, quote_via=lambda s, safe, encoding, errors: quote(str(s), safe=""))
        q_hash = _sm3(query.encode("utf-8"))
        if _v5_branch(q_hash, b_hash, ts) == 12:
            headers = {
                "x-khronos": str(ts),
                "x-helios": _helios(ts),
                "x-medusa": _medusa(q_hash, b_hash, ts, str(values.get("device_id", "")),
                                    field21, nonce, started_ms, values),
            }
            if body is not None:
                headers["x-ss-stub"] = b_hash.hex().upper()
                headers["x-ss-req-ticket"] = str(ticket)
            return f"{base}?{query}", headers
    raise RuntimeError("V5 簽名分支計算逾時")


# ---------------------------------------------------------------------------
# Spade URL & Content Key + CENC AES-128-CTR Decryption
# ---------------------------------------------------------------------------

def derive_content_key(spade_a: str) -> bytes:
    s = str(spade_a or "").strip().replace("-", "+").replace("_", "/")
    s += "=" * ((4 - len(s) % 4) % 4)
    raw = base64.b64decode(s)
    if len(raw) < 3:
        raise ValueError("spade_a too short")
    v8 = min(len(raw) - (raw[0] ^ raw[1] ^ raw[2]) + 47, len(raw) - 1)
    if v8 < 33:
        raise ValueError("spade_a key length invalid")
    work = bytearray(raw[1:1 + v8])
    a, b = 85, 246
    for i in range(v8):
        old = work[i]
        prev = a if (i & 1) else b
        if i & 1:
            a = old
        else:
            b = old
        pop = bin(i).count("1")
        work[i] = (-21 - pop + (prev ^ old)) & 0xFF
    return bytes.fromhex(bytes(work[1:33]).decode("ascii"))


def decrypt_spade_url(encoded: str, seed: bytes) -> str:
    if not encoded or not seed or AES is None:
        return encoded
    raw = base64.b64decode(encoded)
    if len(raw) < 5 or raw[0] != 0xA8 or raw[2] != 0x01 or raw[3] != 0x00:
        return encoded
    cipher_len = ((len(raw) - 4) // 16) * 16
    if cipher_len <= 0:
        return encoded
    h1 = hashlib.sha512(seed).digest()
    h2 = hashlib.sha512(h1 + REGISTER_SALT).digest()
    decipher = AES.new(h2[:16], AES.MODE_CBC, iv=h2[16:32])
    plain = bytearray(decipher.decrypt(raw[4:4 + cipher_len]))
    if plain:
        pad = plain[-1]
        if 1 <= pad <= 16 and pad <= len(plain):
            plain = plain[:-pad]
    while plain and plain[-1] == 0:
        plain.pop()
    return bytes(plain).decode("utf-8", errors="replace")


def _read_box(data: bytes, offset: int, end: int):
    if offset < 0 or offset + 8 > end:
        return None
    size = struct.unpack_from(">I", data, offset)[0]
    btype = data[offset + 4:offset + 8].decode("latin1")
    hdr = 8
    if size == 1:
        if offset + 16 > end:
            return None
        size = struct.unpack_from(">Q", data, offset + 8)[0]
        hdr = 16
    elif size == 0:
        size = end - offset
    if size < hdr or offset + size > end:
        return None
    return {"offset": offset, "size": size, "type": btype, "body": offset + hdr, "end": offset + size}


def _find_child(data: bytes, start: int, end: int, target: str):
    cur = start
    while cur + 8 <= end:
        box = _read_box(data, cur, end)
        if not box or box["size"] <= 0:
            break
        if box["type"] == target:
            return box
        cur = box["end"]
    return None


def _find_children(data: bytes, start: int, end: int, target: str):
    out, cur = [], start
    while cur + 8 <= end:
        box = _read_box(data, cur, end)
        if not box or box["size"] <= 0:
            break
        if box["type"] == target:
            out.append(box)
        cur = box["end"]
    return out


def _get_tenc_iv_size(data: bytes, stbl: dict) -> int:
    stsd = _find_child(data, stbl["body"], stbl["end"], "stsd")
    if not stsd:
        return 8
    count = struct.unpack_from(">I", data, stsd["body"] + 4)[0]
    cur = stsd["body"] + 8
    for _ in range(count):
        entry = _read_box(data, cur, stsd["end"])
        if not entry:
            break
        if entry["type"] in ("encv", "enca"):
            hdr_sz = 78 if entry["type"] == "encv" else 28
            sinf = _find_child(data, entry["body"] + hdr_sz, entry["end"], "sinf")
            schi = _find_child(data, sinf["body"], sinf["end"], "schi") if sinf else None
            tenc = _find_child(data, schi["body"], schi["end"], "tenc") if schi else None
            if tenc and tenc["end"] >= tenc["body"] + 8:
                iv_sz = data[tenc["body"] + 7]
                if iv_sz in (8, 16):
                    return iv_sz
        cur = entry["end"]
    return 8


def _append_sample_spans(samples: list, data: bytes, pos: int, sample_off: int, sample_sz: int, iv_size: int, has_subsamples: bool):
    iv = data[pos:pos + iv_size].ljust(16, b"\x00")
    pos += iv_size
    if has_subsamples:
        sub_cnt = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        cur, ctr_off = sample_off, 0
        for _ in range(sub_cnt):
            clear_b, prot_b = struct.unpack_from(">HI", data, pos)
            pos += 6
            cur += clear_b
            if prot_b > 0:
                samples.append((cur, cur + prot_b, iv, ctr_off))
                cur += prot_b
                ctr_off += prot_b
    else:
        samples.append((sample_off, sample_off + sample_sz, iv, 0))


def _parse_cenc_track(data: bytes, trak: dict):
    mdia = _find_child(data, trak["body"], trak["end"], "mdia")
    minf = _find_child(data, mdia["body"], mdia["end"], "minf") if mdia else None
    stbl = _find_child(data, minf["body"], minf["end"], "stbl") if minf else None
    if not stbl:
        return []
    stsz = _find_child(data, stbl["body"], stbl["end"], "stsz")
    stsc = _find_child(data, stbl["body"], stbl["end"], "stsc")
    stco = _find_child(data, stbl["body"], stbl["end"], "stco")
    co64 = _find_child(data, stbl["body"], stbl["end"], "co64")
    chunk_box = stco or co64
    if not (stsz and stsc and chunk_box):
        return []

    senc = _find_child(data, stbl["body"], stbl["end"], "senc")
    saiz = _find_child(data, stbl["body"], stbl["end"], "saiz")
    saio = _find_child(data, stbl["body"], stbl["end"], "saio")
    if not senc and not (saiz and saio):
        return []

    sb = stsz["body"]
    sample_size, sample_count = struct.unpack_from(">II", data, sb + 4)
    if sample_size:
        sizes = [sample_size] * sample_count
    else:
        sizes = list(struct.unpack_from(f">{sample_count}I", data, sb + 12))

    cb = chunk_box["body"]
    chunk_count = struct.unpack_from(">I", data, cb + 4)[0]
    fmt = f">{chunk_count}Q" if chunk_box["type"] == "co64" else f">{chunk_count}I"
    offsets = list(struct.unpack_from(fmt, data, cb + 8))

    scb = stsc["body"]
    entry_count = struct.unpack_from(">I", data, scb + 4)[0]
    entries = [struct.unpack_from(">II", data, scb + 8 + i * 12) for i in range(entry_count)]
    spc = []
    for idx in range(len(offsets)):
        sel = 0
        for fc, cnt in entries:
            if fc <= idx + 1:
                sel = cnt
        spc.append(sel)

    sample_ranges = []
    s_idx = 0
    for c_idx, off in enumerate(offsets):
        if s_idx >= sample_count:
            break
        for _ in range(spc[c_idx]):
            if s_idx >= sample_count:
                break
            sz = sizes[s_idx]
            sample_ranges.append((off, sz))
            off += sz
            s_idx += 1

    iv_size = _get_tenc_iv_size(data, stbl)
    samples = []

    if senc:
        senc_flags = int.from_bytes(data[senc["body"] + 1:senc["body"] + 4], "big")
        senc_cnt = struct.unpack_from(">I", data, senc["body"] + 4)[0]
        has_sub = bool(senc_flags & 2)
        pos = senc["body"] + 8
        if not has_sub and senc_cnt > 0 and (senc["end"] - pos) == senc_cnt * 16:
            iv_size = 16
        for i in range(min(senc_cnt, len(sample_ranges))):
            if pos + iv_size > senc["end"]:
                break
            s_off, s_sz = sample_ranges[i]
            if has_sub and pos + iv_size + 2 <= senc["end"]:
                sub_cnt = struct.unpack_from(">H", data, pos + iv_size)[0]
                if pos + iv_size + 2 + sub_cnt * 6 > senc["end"]:
                    break
            _append_sample_spans(samples, data, pos, s_off, s_sz, iv_size, has_sub)
            if has_sub:
                sub_cnt = struct.unpack_from(">H", data, pos + iv_size)[0]
                pos += iv_size + 2 + sub_cnt * 6
            else:
                pos += iv_size
        return samples

    szb = saiz["body"]
    saiz_flags = int.from_bytes(data[szb + 1:szb + 4], "big")
    sz_off = szb + 4 + (8 if (saiz_flags & 1) else 0)
    aux_def = data[sz_off]
    aux_cnt = struct.unpack_from(">I", data, sz_off + 1)[0]
    aux_sizes = [aux_def] * aux_cnt if aux_def else list(data[sz_off + 5:sz_off + 5 + aux_cnt])

    sob = saio["body"]
    saio_ver = data[sob]
    saio_flags = int.from_bytes(data[sob + 1:sob + 4], "big")
    so_off = sob + 4 + (8 if (saio_flags & 1) else 0)
    aux_off = struct.unpack_from(">Q" if saio_ver == 1 else ">I", data, so_off + 4)[0]

    aux_total = sum(max(s, iv_size) for s in aux_sizes)
    if aux_off + aux_total > len(data):
        return []
    a_pos = aux_off
    for i in range(min(len(aux_sizes), len(sample_ranges))):
        s_off, s_sz = sample_ranges[i]
        asz = max(aux_sizes[i], iv_size)
        has_sub = asz > iv_size + 2
        _append_sample_spans(samples, data, a_pos, s_off, s_sz, iv_size, has_sub)
        a_pos += asz
    return samples


def _zero_box_to_free(header: bytearray, box: dict):
    if box["end"] - box["offset"] >= 8:
        header[box["offset"] + 4:box["offset"] + 8] = b"free"
        header[box["body"]:box["end"]] = b"\x00" * (box["end"] - box["body"])


def prepare_cenc_header(head: bytes, key: bytes | None, codec: str):
    cur, moov = 0, None
    while cur + 8 <= len(head):
        box = _read_box(head, cur, len(head))
        if not box or box["size"] <= 0:
            break
        if box["type"] == "moov":
            moov = box
            break
        cur = box["end"]
    if not moov:
        raise ValueError("invalid MP4 moov")

    samples = []
    if key:
        for trak in _find_children(head, moov["body"], moov["end"], "trak"):
            samples.extend(_parse_cenc_track(head, trak))
        samples.sort(key=lambda x: x[0])

    header = bytearray(head[:moov["end"]])
    fallback_v = b"avc1" if codec == "h264" else b"hvc1"

    for trak in _find_children(head, moov["body"], moov["end"], "trak"):
        mdia = _find_child(head, trak["body"], trak["end"], "mdia")
        minf = _find_child(head, mdia["body"], mdia["end"], "minf") if mdia else None
        stbl = _find_child(head, minf["body"], minf["end"], "stbl") if minf else None
        if not stbl:
            continue

        stsd = _find_child(head, stbl["body"], stbl["end"], "stsd")
        if stsd:
            count = struct.unpack_from(">I", head, stsd["body"] + 4)[0]
            e_cur = stsd["body"] + 8
            for _ in range(count):
                entry = _read_box(head, e_cur, stsd["end"])
                if not entry:
                    break
                if entry["type"] in ("encv", "enca"):
                    hdr_sz = 78 if entry["type"] == "encv" else 28
                    sinf = _find_child(head, entry["body"] + hdr_sz, entry["end"], "sinf")
                    if entry["type"] == "encv":
                        frma = _find_child(head, sinf["body"], sinf["end"], "frma") if sinf else None
                        if frma and frma["end"] - frma["body"] == 4:
                            orig = head[frma["body"]:frma["end"]]
                        elif _find_child(head, entry["body"] + hdr_sz, entry["end"], "avcC"):
                            orig = b"avc1"
                        elif _find_child(head, entry["body"] + hdr_sz, entry["end"], "hvcC"):
                            orig = b"hvc1"
                        else:
                            orig = fallback_v
                        header[entry["offset"] + 4:entry["offset"] + 8] = orig
                    else:
                        header[entry["offset"] + 4:entry["offset"] + 8] = b"mp4a"
                    if sinf:
                        _zero_box_to_free(header, sinf)
                e_cur = entry["end"]

        for box_name in ("senc", "saio", "saiz", "sgpd", "sbgp"):
            for b in _find_children(head, stbl["body"], stbl["end"], box_name):
                _zero_box_to_free(header, b)

    return bytes(header), samples


def decrypt_partial(data: bytes, start: int, key: bytes | None, header: bytes, samples: list) -> bytes:
    out = bytearray(data)
    end = start + len(out)
    if start < len(header):
        copy_end = min(end, len(header))
        out[0:copy_end - start] = header[start:copy_end]
    if not key or not samples:
        return bytes(out)
    for s_start, s_end, iv, ctr_off in samples:
        if s_end <= start:
            continue
        if s_start >= end:
            break
        o_start = max(start, s_start)
        o_end = min(end, s_end)
        if o_start >= o_end:
            continue
        rel = ctr_off + (o_start - s_start)
        block, skip = divmod(rel, 16)
        iv_int = (int.from_bytes(iv, "big") + block) & ((1 << 128) - 1)
        ctr = Counter.new(128, initial_value=iv_int)
        cipher = AES.new(key, AES.MODE_CTR, counter=ctr)
        if skip:
            cipher.decrypt(b"\x00" * skip)
        chunk = bytes(out[o_start - start:o_end - start])
        out[o_start - start:o_end - start] = cipher.decrypt(chunk)
    return bytes(out)


# ---------------------------------------------------------------------------
# Spider Implementation
# ---------------------------------------------------------------------------

class Spider(_BaseSpider):
    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._http_local = threading.local()
        self._perf_lock = threading.Lock()
        self._perf_samples = {}
        self._public_cache_lock = threading.Lock()
        self._public_cache = OrderedDict()
        self._search_catalog_lock = threading.Lock()
        self._search_catalog = OrderedDict()
        self._search_metadata = OrderedDict()
        self._app_search_states = OrderedDict()
        self._app_search_lock = threading.RLock()
        self._proxy_base = ""
        self._identity = None
        self._streams = {}
        self._media_cache_lock = threading.Lock()
        self._cache_stream = None
        self._cache_generation = 0
        self._initial_range = None
        self._ahead_range = None
        self._last_media_end = None
        self._sequential_reads = 0
        self._foreground_reads = 0
        self._ahead_worker = None
        self._nonce = base64.urlsafe_b64encode(os.urandom(18)).decode("ascii").rstrip("=")
        self._started_ms = int(time.time() * 1000)

    def getName(self):
        return "紅果短劇"

    def init(self, extend=""):
        if isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                cfg = json.loads(extend)
                self._proxy_base = str(cfg.get("proxy") or "").rstrip("/")
            except ValueError:
                pass
        elif isinstance(extend, str) and extend.strip().startswith("http"):
            self._proxy_base = extend.strip().rstrip("/")
        _LOG.warning("hongguo perf_revision=%s initialized", PERF_REVISION)

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(?:mp4|m3u8)(?:$|[?#])", str(url or ""), re.I))

    def manualVideoCheck(self):
        return False

    # ---- HTTP & SSR helpers ----

    def _remaining_http_budget(self):
        deadline = getattr(self._http_local, "deadline", None)
        return None if deadline is None else deadline - time.monotonic()

    def _http_budget_exhausted(self):
        remaining = self._remaining_http_budget()
        return remaining is not None and remaining <= 0.1

    def _record_latency(self, category, elapsed_ms):
        with self._perf_lock:
            values = self._perf_samples.setdefault(category, [])
            values.append(elapsed_ms)
            del values[:-PERF_SAMPLE_LIMIT]
            count = len(values)
            ordered = sorted(values)
        p50 = ordered[(50 * count + 99) // 100 - 1]
        p95 = ordered[(95 * count + 99) // 100 - 1]
        if count >= 5:
            _LOG.warning("hongguo latency category=%s n=%d p50_ms=%d p95_ms=%d",
                         category, count, p50, p95)
        return count, p50, p95

    def _discard_http_session(self):
        session = getattr(self._http_local, "session", None)
        self._http_local.session = None
        self._http_local.session_used_at = None
        if session is not None:
            session.close()

    def _with_http_budget(self, seconds, operation, *args):
        previous = getattr(self._http_local, "deadline", None)
        previous_count = getattr(self._http_local, "request_count", None)
        self._http_local.request_count = 0
        began = time.monotonic()
        deadline = began + seconds
        self._http_local.deadline = min(previous, deadline) if previous is not None else deadline
        try:
            return operation(*args)
        finally:
            count = self._http_local.request_count
            self._http_local.deadline = previous
            self._http_local.request_count = None if previous_count is None else previous_count + count
            elapsed = int((time.monotonic() - began) * 1000)
            log = _LOG.warning if elapsed >= 1000 or operation.__name__ == "_player_content" else _LOG.debug
            log("hongguo operation=%s elapsed_ms=%d requests=%d",
                operation.__name__, elapsed, count)

    def _http(self, method, url, **kwargs):
        remaining = self._remaining_http_budget()
        if remaining is not None and remaining <= 0.1:
            raise TimeoutError("HTTP operation budget exhausted")
        session = getattr(self._http_local, "session", None)
        used_at = getattr(self._http_local, "session_used_at", None)
        if session is not None and used_at is not None and time.monotonic() - used_at >= HTTP_SESSION_IDLE_LIMIT:
            self._discard_http_session()
            session = None
        if session is None:
            session = requests.Session()
            self._http_local.session = session
        session.cookies.clear()
        timeout = kwargs.get("timeout")
        if isinstance(timeout, (int, float)) and timeout > 0:
            connect, read = min(HTTP_CONNECT_LIMIT, timeout), timeout
            if remaining is not None:
                connect = min(connect, max(0.05, remaining * 0.25))
                read = min(read, max(0.05, remaining - connect))
            kwargs["timeout"] = (connect, read)
        elif remaining is not None:
            connect = min(HTTP_CONNECT_LIMIT, remaining * 0.25)
            kwargs["timeout"] = (connect, remaining - connect)
        began = time.monotonic()
        status = "error"
        count = getattr(self._http_local, "request_count", None)
        if count is not None:
            self._http_local.request_count = count + 1
        try:
            response = session.request(method, url, **kwargs)
            status = response.status_code
            return response
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            self._discard_http_session()
            raise
        finally:
            session.cookies.clear()
            if getattr(self._http_local, "session", None) is session:
                self._http_local.session_used_at = time.monotonic()
            elapsed = int((time.monotonic() - began) * 1000)
            log = _LOG.warning if elapsed >= 1500 else _LOG.debug
            log("hongguo http method=%s status=%s elapsed_ms=%d", method, status, elapsed)

    @staticmethod
    def _public_cache_age(headers):
        directives = {}
        for item in str(headers.get("Cache-Control", "")).lower().split(","):
            name, _, value = item.strip().partition("=")
            directives[name] = value.strip('"')
        if any(name in directives for name in ("no-store", "no-cache", "private")):
            return 0
        if "public" not in directives or "max-age" not in directives or headers.get("Set-Cookie"):
            return 0
        try:
            return max(0.0, min(PUBLIC_CACHE_MAX_AGE,
                                float(int(directives["max-age"]) - int(headers.get("Age", 0)))))
        except (TypeError, ValueError):
            return 0

    def _public_cached(self, key):
        with self._public_cache_lock:
            entry = self._public_cache.get(key)
            if entry is None:
                return None
            expires, data = entry
            if expires <= time.monotonic():
                self._public_cache.pop(key, None)
                return None
            self._public_cache.move_to_end(key)
        return json.loads(data)

    def _remember_public(self, key, value, headers):
        age = self._public_cache_age(headers)
        if age <= 0:
            return
        data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > PUBLIC_CACHE_MAX_BYTES:
            return
        with self._public_cache_lock:
            self._public_cache[key] = (time.monotonic() + age, data)
            self._public_cache.move_to_end(key)
            while len(self._public_cache) > PUBLIC_CACHE_LIMIT:
                self._public_cache.popitem(last=False)

    def _router_data(self, url: str) -> dict:
        cacheable = url.startswith((f"{SITE}/category?", f"{SITE}/rank/"))
        if cacheable:
            cached = self._public_cached(url)
            if cached is not None:
                return cached
        r = self._http("GET", url, headers={"User-Agent": WEB_UA, "Accept-Language": "zh-CN,zh;q=0.9"}, timeout=15)
        r.raise_for_status()
        text = r.text
        idx = text.find("_ROUTER_DATA")
        if idx < 0:
            raise RuntimeError("頁面缺少 _ROUTER_DATA")
        first = text.find("{", idx)
        if first < 0:
            raise RuntimeError("路由資料格式錯誤")
        val, _ = json.JSONDecoder().raw_decode(text, first)
        if cacheable and isinstance(val, dict) and val.get("loaderData"):
            self._remember_public(url, val, r.headers)
        return val

    @staticmethod
    def _clean_url(u) -> str:
        return str(u or "").replace("\\/", "/").replace("\\u0026", "&").replace("&amp;", "&").strip()

    def _to_vod(self, item: dict) -> dict:
        src = item.get("video_data") if isinstance(item.get("video_data"), dict) else item
        sid = str(src.get("series_id") or src.get("seriesId") or src.get("id") or "").strip()
        title = str(src.get("series_name") or src.get("series_title") or src.get("title") or item.get("name") or "").strip()
        pic = self._clean_url(src.get("series_cover") or src.get("cover"))
        cnt = src.get("episode_cnt") or src.get("episodeCount") or 0
        rem = str(src.get("episode_right_text") or "").strip() or (f"全{cnt}集" if cnt else "")
        intro = str(src.get("series_intro") or src.get("intro") or item.get("series_intro") or "")
        return {"vod_id": sid, "vod_name": title, "vod_pic": pic, "vod_remarks": rem, "vod_content": intro}

    # ---- Anonymous Device & V5 API ----

    def _get_identity(self, fresh: bool = False) -> dict:
        with self._lock:
            if not fresh and self._identity and time.time() - self._identity["ts"] < 21600:
                return self._identity
            if AES is None:
                raise RuntimeError("缺少 pycryptodome (Crypto.Cipher.AES)")
            now = int(time.time() * 1000)
            cdid = str(uuid.uuid4())
            header = {
                "display_name": "红果免费短剧", "update_version_code": 74532, "manifest_version_code": 74532,
                "app_version_minor": "7.4.5.32", "aid": 8662, "channel": "update_64", "package": "com.phoenix.read",
                "app_version": "7.4.5.32", "version_code": 74532, "sdk_version": "3.7.0-rc.34-fanqie-xiaoshuo",
                "sdk_target_version": 29, "git_hash": "3a88f4e", "os": "Android", "os_version": "16", "os_api": 36,
                "device_model": "25053RT47C", "device_brand": "Redmi", "device_manufacturer": "Redmi",
                "cpu_abi": "arm64-v8a", "release_build": "b5e187f", "density_dpi": 520, "display_density": "mdpi",
                "resolution": "1280x2772", "language": "zh", "timezone": 8, "access": "wifi", "not_request_sender": 0,
                "carrier": "CHINA MOBILE", "mcc_mnc": "46000", "rom": "eng.root.20231116.160340",
                "rom_version": "W528JS release-keys", "cdid": cdid, "sig_hash": "56a962410c494bbaf0b58dba20cae56f",
                "openudid": os.urandom(8).hex(), "clientudid": str(uuid.uuid4()), "ipv6_list": [], "region": "CN",
                "tz_name": "Asia/Shanghai", "tz_offset": 28800, "sim_region": "cn", "sim_serial_number": [],
                "oaid_may_support": False, "req_id": str(uuid.uuid4()), "device_platform": "android",
                "custom": {"account_region_src": "fallback", "account_region": "cn", "host_bit": 64, "dragon_device_type": "phone"},
                "pre_installed_channel": "", "apk_first_install_time": now, "is_system_app": 0, "sdk_flavor": "china", "guest_mode": 0,
            }
            comp = gzip.compress(json.dumps({"magic_tag": "ss_app_log", "header": header, "_gen_time": now}).encode("utf-8"))
            rnd = os.urandom(32)
            derived = hashlib.sha512(hashlib.sha512(rnd).digest() + REGISTER_SALT).digest()
            plain = hashlib.sha512(comp).digest() + comp
            pad_len = 16 - (len(plain) % 16)
            plain += bytes([pad_len]) * pad_len
            enc = AES.new(derived[:16], AES.MODE_CBC, iv=derived[16:32]).encrypt(plain)
            body = bytes.fromhex("746305100000") + rnd + enc
            hdrs = {
                "User-Agent": REGISTER_UA, "Accept": "application/json",
                "Content-Type": "application/octet-stream;tt-data=a", "log-encode-type": "gzip",
                "x-ss-dp": "8662", "x-ss-req-ticket": str(now), "x-vc-bdturing-sdk-version": "4.0.3.cn",
                "lc": "101", "sdk-version": "2", "passport-sdk-version": "5051452",
                "x-neptune": "-8|50:51:59:30:40:47:49:39", "x-ss-stub": hashlib.md5(body).hexdigest().upper(),
            }
            last_err = None
            for reg_url in REGISTER_URLS:
                try:
                    resp = self._http("POST", reg_url, data=body, headers=hdrs, timeout=10)
                    data = resp.json()
                    did = str(data.get("device_id_str") or data.get("device_id") or "")
                    iid = str(data.get("install_id_str") or data.get("install_id") or "")
                    if did and iid:
                        self._identity = {"device_id": did, "iid": iid, "cdid": cdid, "ts": time.time()}
                        return self._identity
                except Exception as exc:
                    last_err = exc
            raise RuntimeError(f"裝置註冊失敗: {last_err}")

    def _v5_post(self, url_base: str, values: dict, payload: dict, field21: int = 369, timeout: int = 4) -> dict:
        body = gzip.compress(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        url, hdrs = sign_v5(url_base, values, body, int(time.time() * 1000), field21, self._nonce, self._started_ms)
        hdrs.update({
            "User-Agent": V5_UA,
            "Accept": "application/json; charset=utf-8,application/x-protobuf",
            "Content-Type": "application/json; charset=utf-8",
            "Content-Encoding": "gzip",
            "x-ss-dp": "8662",
            "lc": "101",
            "x-xs-from-web": "0",
        })
        r = self._http("POST", url, data=body, headers=hdrs, timeout=timeout)
        if not r.text.strip():
            raise RuntimeError("上游回傳空正文（風控）")
        return r.json()

    def _v5_get(self, url_base: str, values: dict, timeout: int = 4) -> dict:
        url, hdrs = sign_v5(url_base, values, None, int(time.time() * 1000), 369, self._nonce, self._started_ms)
        hdrs.update({
            "User-Agent": V5_UA,
            "Accept": "application/json; charset=utf-8,application/x-protobuf",
            "x-ss-dp": "8662",
            "lc": "101",
            "x-xs-from-web": "0",
        })
        r = self._http("GET", url, headers=hdrs, timeout=timeout)
        if not r.text.strip():
            raise RuntimeError("上游回傳空正文（風控）")
        return r.json()

    # ---- CatVod / webhtv Spider Methods ----

    def homeContent(self, filter):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CONTENT_TYPES]
        filters = {tid: CATEGORY_FILTERS for tid, _ in CONTENT_TYPES if not tid.startswith("rank:")}
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        return {"list": self.categoryContent("real-drama", "1", False, {})["list"][:12]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        result = self._category_content(tid, pg, filter, extend)
        self._remember_search_catalog(result.get("list", []))
        return result

    def _category_content(self, tid, pg, filter=False, extend=None):
        page = max(1, int(pg or 1))
        tid = str(tid or "real-drama")
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except ValueError:
                extend = {}
        try:
            if tid.startswith("rank:"):
                route = tid.split(":", 1)[1]
                suffix = f"?page={page}" if page > 1 else ""
                data = self._router_data(f"{SITE}/rank/{route}{suffix}")
                loader = data.get("loaderData", {})
                rank_list = []
                for val in loader.values():
                    if isinstance(val, dict):
                        c = val.get("content") if isinstance(val.get("content"), dict) else val
                        if isinstance(c.get("rankList"), list):
                            rank_list = c["rankList"]
                            break
                items = [self._to_vod(x) for x in rank_list]
                return {"page": page, "pagecount": page + 1 if items else page, "limit": len(items) or 24,
                        "total": page * 24 + (1 if items else 0), "list": [x for x in items if x["vod_id"]]}

            params = {"tab": "1", "sort_type": "1"}
            if tid in ("comic-drama", "ai-drama"):
                params["category_type"] = tid
                params.pop("tab", None)
            if isinstance(extend, dict):
                for k in ("background", "topic", "gender", "sort_type"):
                    if extend.get(k):
                        params[k] = str(extend[k])
            if page > 1:
                params["page"] = str(page)
            data = self._router_data(f"{SITE}/category?{urlencode(params)}")
            loader = data.get("loaderData", {})
            cp = loader.get("category_page") or loader.get("category_$") or {}
            raw_list = cp.get("recommendList") or (cp.get("categoryData") or {}).get("recommendList") or []
            items = [self._to_vod(x) for x in raw_list]
            return {"page": page, "pagecount": page + 1 if len(items) >= 20 else page,
                    "limit": 24, "total": 999, "list": [x for x in items if x["vod_id"]]}
        except Exception:
            return {"page": page, "pagecount": page, "limit": 24, "total": 0, "list": []}

    @staticmethod
    def _search_payload(payload):
        if not isinstance(payload, dict):
            raise ValueError("search response is not an object")
        code = payload.get("code")
        if code not in (None, 0, "0", 200, "200"):
            # Do not treat explicit upstream refusal or validation errors as no results.
            raise ValueError("search upstream code=" + str(code)[:80])
        queue = [(payload, 0)]
        while queue:
            node, depth = queue.pop(0)
            for name in ("searchList", "search_list"):
                rows = node.get(name)
                if isinstance(rows, list):
                    return rows, node
            if depth < 4:
                for name in ("data", "result", "content", "searchData", "searchResult"):
                    child = node.get(name)
                    if isinstance(child, dict):
                        queue.append((child, depth + 1))
        raise ValueError("unrecognized search response")

    def _search_items(self, rows):
        from html import unescape
        items, seen = [], set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            src = row.get("video_data")
            if isinstance(src, list):
                src = next((x for x in src if isinstance(x, dict) and x), None)
            src = src if isinstance(src, dict) and src else row
            sid = str(src.get("series_id") or src.get("seriesId") or row.get("series_id")
                      or row.get("keyword") or "").strip()
            if not re.fullmatch(r"\d{6,}", sid) or sid in seen:
                continue
            title = unescape(str(src.get("series_name") or src.get("series_title")
                                 or row.get("name") or src.get("title") or "").strip())
            if not title:
                continue
            normalized = dict(src, series_id=sid, series_name=title)
            try:
                item = self._to_vod(dict(row, video_data=normalized))
            except (TypeError, ValueError, AttributeError):
                continue
            seen.add(sid)
            items.append(item)
        return items

    @staticmethod
    def _search_number(value, default):
        try:
            return max(0, int(value))
        except (ValueError, TypeError, OverflowError):
            return default

    def _search_result(self, payload, page):
        rows, meta = self._search_payload(payload)
        actual_page = self._search_number(meta.get("pageNum", payload.get("pageNum")), page)
        if actual_page != page:
            raise ValueError("search page mismatch")
        items = self._search_items(rows)
        if rows and not items:
            raise ValueError("nonempty search list has no recognized dramas")
        more = meta.get("hasMore", meta.get("has_more", payload.get("hasMore", False)))
        more = more is True or str(more).lower() in ("1", "true")
        pages = meta.get("totalPages", meta.get("total_pages", payload.get("totalPages")))
        total = meta.get("totalCount", meta.get("total_count", payload.get("totalCount")))
        return {"page": page, "pagecount": max(page + int(more), self._search_number(pages, page)),
                "limit": 10, "total": self._search_number(total, len(items)), "list": items}

    @staticmethod
    def _search_normalize(value):
        import unicodedata
        value = unicodedata.normalize("NFKC", str(value or "")).casefold()
        return "".join(ch for ch in value if not ch.isspace() and not unicodedata.category(ch).startswith("P"))

    def _remember_search_catalog(self, items):
        now = time.monotonic()
        with self._search_catalog_lock:
            for item in items:
                if not isinstance(item, dict):
                    continue
                sid = str(item.get("vod_id") or "")
                if not re.fullmatch(r"\d{6,}", sid) or not item.get("vod_name"):
                    continue
                self._search_catalog[sid] = (now, dict(item))
                self._search_catalog.move_to_end(sid)
            while len(self._search_catalog) > 1200:
                self._search_catalog.popitem(last=False)

    def _catalog_matches(self, word):
        needle = self._search_normalize(word)
        if not needle:
            return []
        now = time.monotonic()
        matches = []
        with self._search_catalog_lock:
            for sid, (seen_at, item) in list(self._search_catalog.items()):
                if now - seen_at > 600:
                    self._search_catalog.pop(sid, None)
                    continue
                title = self._search_normalize(item.get("vod_name"))
                if needle in title:
                    matches.append((0 if title == needle else 1, dict(item)))
        matches.sort(key=lambda row: row[0])
        return [item for _, item in matches]

    def _catalog_search_fallback(self, word, page, empty, reason, allow_fetch):
        # This is only an index of publicly browsed titles, never a full-site search.
        # Do not send further requests after a denial, verification or rate limit.
        if page != 1:
            return dict(empty, msg=reason)
        items = self._catalog_matches(word)
        if allow_fetch and len(items) < 10:
            for tid, category_page in (("real-drama", 1), ("comic-drama", 1),
                                       ("ai-drama", 1), ("real-drama", 2)):
                remaining = self._remaining_http_budget()
                if remaining is not None and remaining < 1.0:
                    break
                try:
                    self._with_http_budget(min(2.5, remaining) if remaining is not None else 2.5,
                                           self.categoryContent, tid, str(category_page), False,
                                           {"sort_type": "2"})
                except Exception as exc:
                    _LOG.warning("hongguo catalog search category=%s error=%s", tid, type(exc).__name__)
                items = self._catalog_matches(word)
                if len(items) >= 10:
                    break
        _LOG.warning("hongguo search revision=catalog-v3 source=catalog rows=%d reason=%s",
                     len(items), reason)
        return {"page": 1, "pagecount": 1, "limit": max(10, len(items)), "total": len(items),
                "list": items, "search_source": "catalog", "partial": True,
                "msg": reason + "；僅搜尋公開分類索引，非完整劇庫"}

    @staticmethod
    def _app_search_parse(payload, cursor):
        from html import unescape
        if not isinstance(payload, dict):
            raise ValueError("APP_SEARCH_INVALID")
        if str(payload.get("code", 0)) != "0":
            raise PermissionError("APP_SEARCH_BUSINESS_REJECTED")
        tabs = payload.get("search_tabs")
        if not isinstance(tabs, list):
            data = payload.get("data")
            tabs = data.get("search_tabs") if isinstance(data, dict) else None
        if not isinstance(tabs, list):
            raise ValueError("APP_SEARCH_SCHEMA")
        general = bool(cursor.get("general"))
        tab_type = "11" if general else "29"
        titles = ("综合",) if general else ("剧集", "短剧")
        tabs = [tab for tab in tabs if isinstance(tab, dict)]
        tab = next((tab for tab in tabs if str(tab.get("tab_type")) == tab_type), None)
        if tab is None:
            tab = next((tab for tab in tabs if tab.get("title") in titles), None)
        if tab is None:
            return [], None, False
        items, seen = [], set()
        rows = tab.get("data")
        if not isinstance(rows, list):
            rows = []
        for cell in rows:
            if not isinstance(cell, dict) or not isinstance(cell.get("video_data"), list):
                continue
            for video in cell["video_data"]:
                if not isinstance(video, dict) or video.get("disable_play") is True:
                    continue
                detail = video.get("video_detail")
                detail = detail if isinstance(detail, dict) else {}
                sid = str(detail.get("series_id_str") or video.get("series_id_str") or
                          video.get("series_id") or detail.get("series_id") or "").strip()
                title = unescape(re.sub(r"<[^>]*>", "", str(detail.get("series_title") or video.get("title") or ""))).strip()
                if not re.fullmatch(r"\d{10,30}", sid) or sid in seen or not title:
                    continue
                seen.add(sid)
                cover = str(detail.get("series_cover") or video.get("cover") or "").replace("\\/", "/").replace("\\u0026", "&")
                if not cover.startswith(("https://", "http://")):
                    cover = ""
                try:
                    count = max(0, int(detail.get("episode_cnt") or video.get("episode_cnt") or 0))
                except (ValueError, TypeError):
                    count = 0
                items.append({"vod_id": sid, "vod_name": title, "vod_pic": cover,
                              "vod_remarks": f"全{count}集" if count else "",
                              "vod_content": str(detail.get("series_intro") or video.get("series_intro") or ""),
                              "vod_total": count})
        more = tab.get("has_more") is True
        if not more:
            return items, None, True
        try:
            offset = int(tab.get("next_offset"))
        except (ValueError, TypeError):
            raise ValueError("APP_SEARCH_CURSOR_INVALID")
        if offset <= int(cursor.get("offset", 0)):
            raise ValueError("APP_SEARCH_CURSOR_STALLED")
        return items, {"offset": offset, "passback": str(tab.get("passback") or ""),
                       "search_id": str(tab.get("search_id") or ""), "general": general}, True

    def _app_search_request(self, word, cursor):
        # Search metadata only. Reuse this project's existing guest and V5 signer.
        # THLRedGuo's build-injected signing profile is not present in its public source.
        ident = self._get_identity()
        general = bool(cursor.get("general"))
        offset = int(cursor.get("offset", 0))
        now_ms = int(time.time() * 1000)
        values = {
            "device_platform": "android", "os": "android", "ssmix": "a", "cdid": ident["cdid"],
            "channel": "update_64", "aid": "8662", "app_name": "novelread",
            "version_code": "74332", "version_name": "7.4.3.32",
            "manifest_version_code": "74332", "update_version_code": "74332",
            "resolution": "1280*2772", "dpi": "520", "device_type": "25053RT47C",
            "device_brand": "Redmi", "language": "zh", "os_api": "36", "os_version": "16",
            "ac": "wifi", "host_abi": "arm64-v8a", "dragon_device_type": "phone",
            "pv_player": "74332", "compliance_status": "0",
            "iid": ident["iid"], "device_id": ident["device_id"],
            "query": word, "count": "0", "offset": str(offset),
            "tab_type": "11" if general else "29", "tab_name": "" if general else "feed",
            "search_source": "1", "use_correct": "false", "use_lynx": "false",
            "user_is_login": "0", "bookshelf_search_plan": "4", "bookstore_tab": "16",
            "is_first_enter_search": "true" if offset == 0 else "false",
            "ts": str(now_ms // 1000),
        }
        for key in ("passback", "search_id"):
            if cursor.get(key):
                values[key] = cursor[key]
        url, headers = sign_v5(f"{READING_HOST}/reading/bookapi/search/tab/v", values, None,
                               now_ms, 369, self._nonce, self._started_ms)
        headers.update({"User-Agent": V5_UA, "Accept": "application/json",
                        "x-ss-dp": "8662", "lc": "101", "x-xs-from-web": "0"})
        response = self._http("GET", url, headers=headers, timeout=6, allow_redirects=False)
        status = response.status_code
        _LOG.warning("hongguo search revision=app-v4 tab=%s HTTP=%d", values["tab_type"], status)
        if status in (401, 403, 429) or 300 <= status < 400:
            raise PermissionError("APP_SEARCH_HTTP_" + str(status))
        response.raise_for_status()
        return self._app_search_parse(response.json(), cursor)

    @staticmethod
    def _season_title(value):
        """Recognize explicit seasons and cautious CJK title + numeric suffix aliases."""
        import unicodedata
        value = unicodedata.normalize("NFKC", str(value or "")).strip()
        match = re.fullmatch(r"(.+?)\s*[\(\[【]?\s*第\s*([0-9]{1,2}|[零〇一二两兩三四五六七八九十]{1,3})\s*([季部])\s*[\)\]】]?", value)
        if not match:
            numeric = re.fullmatch(r"(.{3,}?[^\d\s])\s*([1-9][0-9]?)", value)
            if not numeric or not re.search(r"[\u3400-\u9fff]", numeric.group(1)):
                return None
            return (numeric.group(1).strip(), int(numeric.group(2)), "季")
        base, raw, unit = match.groups()
        base = base.strip(" \t-_:：·")
        if not base:
            return None
        digits = {ch: i for i, ch in enumerate("零一二三四五六七八九")}
        digits.update({"〇": 0, "两": 2, "兩": 2})
        if raw.isascii() and raw.isdigit():
            number = int(raw)
        elif raw in digits:
            number = digits[raw]
        elif raw.count("十") == 1:
            left, right = raw.split("十")
            if (left and (left not in digits or digits[left] == 0)) or (right and (right not in digits or digits[right] == 0)):
                return None
            number = (digits[left] if left else 1) * 10 + (digits[right] if right else 0)
        else:
            return None
        return (base, number, unit) if 1 <= number <= 99 else None

    def _season_matches(self, title, target):
        parsed = self._season_title(title)
        return bool(parsed and parsed[1:] == target[1:] and
                    self._search_normalize(parsed[0]) == self._search_normalize(target[0]))

    def _season_queries(self, word, target):
        base, number, unit = target
        digits = "零一二三四五六七八九"
        chinese = digits[number] if number < 10 else (
            ("" if number < 20 else digits[number // 10]) + "十" +
            (digits[number % 10] if number % 10 else ""))
        candidates = [f"{base}第{number}{unit}", f"{base}第{chinese}{unit}"]
        if unit == "季" and self._search_normalize(word) != self._search_normalize(f"{base}{number}"):
            candidates.append(f"{base}{number}")
        normalized = self._search_normalize(word)
        # Reserve the second request for the series' base title.
        variants = [q for q in candidates if self._search_normalize(q) != normalized]
        # Explicit seasons prefer the Arabic/Chinese alternate; numeric suffixes also use the base title.
        return variants[:1] + [base]

    def _season_rank_candidates(self, target):
        # The public new-release charts contain titles that may not yet be indexed by search.
        # At most two pages, only after a successful search, never after an explicit rejection.
        for route, page in (("new-ai-drama", 1), ("new-ai-drama", 2)):
            remaining = self._remaining_http_budget()
            if remaining is not None and remaining < 1:
                break
            suffix = f"?page={page}" if page > 1 else ""
            try:
                payload = self._with_http_budget(2.5, self._router_data, f"{SITE}/rank/{route}{suffix}")
                loader = payload.get("loaderData", {})
                rank_list = None
                for value in loader.values():
                    if not isinstance(value, dict):
                        continue
                    content = value.get("content")
                    content = content if isinstance(content, dict) else value
                    if isinstance(content.get("rankList"), list):
                        rank_list = content["rankList"]
                        break
                if rank_list is None:
                    break
                rows = [self._to_vod(row) for row in rank_list if isinstance(row, dict)]
                self._remember_search_catalog(rows)
                matches = [row for row in rows if re.fullmatch(r"\d{6,}", str(row.get("vod_id") or ""))
                           and self._season_matches(row.get("vod_name"), target)]
                if matches:
                    return matches
                if not rows:
                    break
            except Exception as exc:
                _LOG.warning("hongguo new release supplement stopped=%s", type(exc).__name__)
                break
        return []

    def _search_season_supplement(self, word, page, empty):
        result = self._search_dispatch(word, page, empty)
        target = self._season_title(word)
        if page != 1 or target is None or not isinstance(result, dict):
            return result
        primary = list(result.get("list") or [])
        state = self._app_search_states.get(word)
        if not state or result.get("msg") or result.get("search_source") == "catalog":
            return result
        source = state.get("source")
        if source not in ("app", "web"):
            return result
        # Never restart a rejected request or overwrite a valid primary cursor.
        matches = [item for item in primary if self._season_matches(item.get("vod_name"), target)]
        seen = {str(item.get("vod_id")) for item in primary}
        if not matches and self._search_normalize(word) == self._search_normalize(f"{target[0]}{target[1]}"):
            for item in self._season_rank_candidates(target):
                sid = str(item.get("vod_id") or "")
                if sid and sid not in seen:
                    seen.add(sid)
                    matches.append(item)
        if not matches:
            for query in self._season_queries(word, target):
                remaining = self._remaining_http_budget()
                if remaining is not None and remaining < 1.0:
                    break
                try:
                    if source == "app":
                        cursor = {"general": bool(state.get("season_general"))}
                        candidates, _, found = self._with_http_budget(2.5, self._app_search_request, query, cursor)
                        if not found:
                            break
                    else:
                        extra = self._with_http_budget(2.5, self._search_content, query, 1,
                                                       {"page": 1, "pagecount": 1, "limit": 10, "total": 0, "list": []})
                        if extra.get("msg") or extra.get("search_source") == "catalog":
                            break
                        candidates = extra.get("list") or []
                except PermissionError:
                    break
                except Exception as exc:
                    _LOG.warning("hongguo season supplement stopped=%s", type(exc).__name__)
                    break
                for item in candidates:
                    sid = str(item.get("vod_id") or "")
                    if sid and sid not in seen and self._season_matches(item.get("vod_name"), target):
                        seen.add(sid)
                        matches.append(item)
                if matches:
                    break
        if not matches:
            return result
        matched_ids = {str(item.get("vod_id")) for item in matches}
        merged = matches + [item for item in primary if str(item.get("vod_id")) not in matched_ids]
        self._remember_search_catalog(matches)
        output = dict(result, list=merged, total=max(len(merged), int(result.get("total") or 0)))
        if source == "app":
            state["seen"].update(matched_ids)
            state["pages"][1] = output
        _LOG.warning("hongguo season supplement requested=%d matched=%d rows=%d",
                     target[1], len(matches), len(merged))
        return output

    def _remember_search_metadata(self, item):
        if not isinstance(item, dict):
            return
        sid = str(item.get("vod_id") or "")
        pic = self._clean_url(item.get("vod_pic"))
        if not re.fullmatch(r"\d{6,30}", sid) or not pic.startswith(("https://", "http://")):
            return
        metadata = {"vod_pic": pic}
        for key in ("vod_content", "vod_remarks"):
            if item.get(key):
                metadata[key] = item[key]
        with self._search_catalog_lock:
            self._search_metadata[sid] = (time.monotonic(), metadata)
            self._search_metadata.move_to_end(sid)
            while len(self._search_metadata) > 128:
                self._search_metadata.popitem(last=False)

    def _hydrate_verified_search(self, result, allow_fetch=True):
        # Metadata only: never resolve media or episodes just to populate a search poster.
        for row in result.get("list", []):
            sid = str(row.get("vod_id") or "")
            if row.get("vod_pic") or not re.fullmatch(r"\d{6,30}", sid):
                continue
            with self._search_catalog_lock:
                cached = self._search_metadata.get(sid)
                catalog = self._search_catalog.get(sid)
            metadata = None
            if cached is not None:
                age = time.monotonic() - cached[0]
                if age < (3600 if cached[1] else 60):
                    metadata = cached[1]
            if (metadata is None or not metadata) and catalog and time.monotonic() - catalog[0] < 600:
                item = catalog[1]
                if item.get("vod_pic"):
                    self._remember_search_metadata(item)
                    metadata = {key: item[key] for key in ("vod_pic", "vod_content", "vod_remarks") if item.get(key)}
            if metadata is None and allow_fetch:
                try:
                    payload = self._with_http_budget(4, self._router_data, f"{SITE}/detail?series_id={quote(sid)}")
                    loader = payload.get("loaderData") or {}
                    sd = (loader.get("detail_page") or {}).get("seriesDetail") or {}
                    returned_id = str(sd.get("series_id_str") or sd.get("series_id") or sd.get("seriesId") or sid)
                    expected = self._search_normalize(row.get("vod_name"))
                    actual = self._search_normalize(sd.get("series_name") or sd.get("series_title") or "")
                    if returned_id != sid or not actual or actual != expected:
                        raise ValueError("Public detail title or id mismatch")
                    candidate = self._to_vod(dict(sd, series_id=sid))
                    candidate["vod_pic"] = self._clean_url(sd.get("series_cover") or sd.get("cover_url") or sd.get("cover"))
                    if not candidate["vod_pic"].startswith(("https://", "http://")):
                        raise ValueError("Public detail poster unavailable")
                    self._remember_search_metadata(candidate)
                    metadata = {key: candidate[key] for key in ("vod_pic", "vod_content", "vod_remarks") if candidate.get(key)}
                except Exception as exc:
                    _LOG.warning("hongguo search poster hydration unavailable=%s", type(exc).__name__)
                    with self._search_catalog_lock:
                        # Do not overwrite a valid entry populated concurrently by detailContent.
                        if not self._search_metadata.get(sid, (0, {}))[1]:
                            self._search_metadata[sid] = (time.monotonic(), {})
                            self._search_metadata.move_to_end(sid)
                            while len(self._search_metadata) > 128:
                                self._search_metadata.popitem(last=False)
            if metadata:
                for key, value in metadata.items():
                    if not row.get(key):
                        row[key] = value
        return result

    def _verified_public_title_search(self, word, page):
        """Small, source-verified metadata index. No network or playback access implied."""
        # Official public detail, verified 2026-12-11:
        # https://hongguoduanju.com/detail?series_id=7715716794266176537
        title = "实习教师之我把倒数班带成传奇6"
        sid = "7715716794266176537"
        bases = ("实习教师之我把倒数班带成传奇", "實習教師之我把倒數班帶成傳奇")
        aliases = {self._search_normalize(base + suffix)
                   for base in bases for suffix in ("6", "第6季", "第六季", "六季")}
        normalized = self._search_normalize(word)
        exact_reference = str(word).strip() in (
            sid, f"{SITE}/detail?series_id={sid}", f"{SITE}/player/{sid}")
        # A title fragment also finds this verified record. Strip only known sixth-season
        # suffixes, require at least two CJK characters, and never match another season.
        exact_title = normalized in aliases
        stem = re.sub(r"(?:第6季|第六季|六季|6)$", "", normalized)
        family = (not exact_title and not exact_reference
                  and len(re.findall(r"[\u3400-\u9fff]", stem)) >= 2
                  and any(stem in self._search_normalize(base) for base in bases))
        if family and page != 1:
            return None  # Preserve ordinary upstream pagination.
        if not exact_title and not exact_reference and not family:
            return None
        rows = [{"vod_id": sid, "vod_name": title, "vod_pic": "",
                 "vod_remarks": "全153集", "vod_content": "",
                 "vod_total": 153}] if page == 1 else []
        return {"page": page, "pagecount": 1, "limit": 10, "total": 1,
                "list": rows, "search_source": "verified_public_family" if family else "verified_public_metadata"}

    def _merge_verified_family(self, word, result, verified):
        # Preserve upstream seasons, their richer metadata and pagination.
        primary = list(result.get("list") or [])
        seen = {str(item.get("vod_id")) for item in primary if isinstance(item, dict)}
        extra = [item for item in verified["list"] if str(item["vod_id"]) not in seen]
        indexed = {str(item["vod_id"]): item for item in verified["list"]}
        primary = [dict(item, **{k: indexed[str(item.get("vod_id"))][k] for k in ("vod_pic", "vod_content")
                                if not item.get(k) and indexed[str(item.get("vod_id"))].get(k)})
                   if isinstance(item, dict) and str(item.get("vod_id")) in indexed else item
                   for item in primary]
        if not extra:
            return dict(result, list=primary)
        merged = primary + extra
        output = dict(result, list=merged, total=max(len(merged), int(result.get("total") or 0)),
                      verified_public_supplement=len(extra))
        state = self._app_search_states.get(word)
        if state and state.get("source") == "app":
            state["seen"].update(str(item["vod_id"]) for item in extra)
            state["pages"][1] = output
        _LOG.warning("hongguo search revision=public-index-v8 source=family supplemented=%d", len(extra))
        return output

    def searchContent(self, key, quick=False, pg="1"):
        import unicodedata
        try:
            page = max(1, int(pg or 1))
        except (ValueError, TypeError):
            page = 1
        word = unicodedata.normalize("NFKC", str(key or "")).strip()[:80]
        empty = {"page": page, "pagecount": page, "limit": 10, "total": 0, "list": []}
        if not word:
            return empty
        _LOG.warning("hongguo search revision=public-index-v8 invoked page=%d", page)
        verified = self._verified_public_title_search(word, page)
        if verified is not None and verified["search_source"] == "verified_public_metadata":
            _LOG.warning("hongguo search revision=public-index-v8 source=verified_public_metadata rows=%d", len(verified["list"]))
            return self._hydrate_verified_search(verified)
        with self._app_search_lock:
            if verified is None:
                return self._with_http_budget(24, self._search_season_supplement, word, page, empty)
            try:
                # Keep the verified result responsive even when upstream search is slow.
                result = self._with_http_budget(10, self._search_season_supplement, word, page, empty)
            except Exception as exc:
                _LOG.warning("hongguo search revision=public-index-v8 family upstream failure=%s", type(exc).__name__)
                result = dict(empty, partial=True, msg="上游搜尋未完成；保留已核實劇集")
            # Do not initiate another upstream request after an explicit rejection.
            # Hydrate only the verified row; ordinary search rows retain their own metadata.
            permitted = not result.get("msg") and result.get("search_source") != "catalog"
            self._hydrate_verified_search(verified, allow_fetch=permitted)
            return self._merge_verified_family(word, result, verified)

    def _search_dispatch(self, word, page, empty):
        now = time.monotonic()
        state = self._app_search_states.get(word)
        if state is None or now - state["updated"] > 900 or page == 1:
            if page != 1:
                return dict(empty, msg="搜尋分頁已過期，請重新搜尋")
            state = {"updated": now, "source": "app", "cursors": {1: {}}, "pages": {}, "seen": set()}
            self._app_search_states[word] = state
        self._app_search_states.move_to_end(word)
        while len(self._app_search_states) > 8:
            self._app_search_states.popitem(last=False)
        state["updated"] = now
        if state["source"] == "web":
            return self._search_content(word, page, empty)
        if state["source"] == "catalog":
            return self._catalog_search_fallback(word, page, empty, "公開分類索引", False)
        if page in state["pages"]:
            return state["pages"][page]
        cursor = state["cursors"].get(page)
        if cursor is None:
            return dict(empty, msg="搜尋分頁已結束或游標不存在")
        try:
            # Reserve time for the existing public-web path on technical failure.
            items, next_cursor, found = self._with_http_budget(12, self._app_search_request, word, cursor)
            if page == 1:
                state["season_general"] = bool(cursor.get("general"))
            if page == 1 and not items and not cursor.get("general"):
                if not self._http_budget_exhausted():
                    fallback = {"general": True}
                    other_items, other_cursor, other_found = self._with_http_budget(5, self._app_search_request, word, fallback)
                    if other_items or (other_found and not found):
                        items, next_cursor, found = other_items, other_cursor, other_found
                        state["season_general"] = True
            if not found:
                raise ValueError("APP_SEARCH_TAB_MISSING")
            if not items and page == 1:
                raise ValueError("APP_SEARCH_EMPTY")
            items = [item for item in items if item["vod_id"] not in state["seen"]]
            state["seen"].update(item["vod_id"] for item in items)
            self._remember_search_catalog(items)
            result = {"page": page, "pagecount": page + int(next_cursor is not None),
                      "limit": 10, "total": len(state["seen"]) + int(next_cursor is not None),
                      "list": items, "search_source": "app"}
            state["pages"][page] = result
            if next_cursor is not None:
                state["cursors"][page + 1] = next_cursor
            _LOG.warning("hongguo search revision=app-v4 source=app page=%d rows=%d", page, len(items))
            return result
        except PermissionError as exc:
            _LOG.warning("hongguo search revision=app-v4 rejected=%s", str(exc))
            if page == 1:
                state["source"] = "catalog"
                return self._catalog_search_fallback(word, page, empty, str(exc), False)
            return dict(empty, msg=str(exc))
        except Exception as exc:
            _LOG.warning("hongguo search revision=app-v4 technical failure=%s", type(exc).__name__)
            if page != 1:
                return dict(empty, msg="原生搜尋分頁失敗，請重試")
            state["source"] = "web"
            result = self._search_content(word, page, empty)
            if result.get("search_source") == "catalog":
                state["source"] = "catalog"
            return result

    def _search_content(self, word, page, empty):
        # Public web search, then an independent bounded index of public category titles.
        params = {"aid": "8662", "query": word, "page": str(page)}
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": f"{SITE}/",
            "Connection": "close",
        }
        reason = "紅果搜尋連線失敗或逾時"
        allow_fetch = True
        for attempt in range(2):
            try:
                r = self._http("GET", f"{SITE}/api/search/result", params=params,
                               headers=headers, timeout=4, allow_redirects=False)
                status = r.status_code
                if status == 200:
                    payload = r.json()
                    if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0", 200, "200"):
                        reason = "紅果搜尋服務錯誤：" + str(payload.get("code"))[:80]
                        allow_fetch = False
                        break
                    result = self._search_result(payload, page)
                    self._remember_search_catalog(result["list"])
                    _LOG.warning("hongguo search revision=catalog-v3 source=web page=%d rows=%d",
                                 page, len(result["list"]))
                    if result["list"] or page > 1 or self._season_title(word):
                        return result
                    reason = "官網搜尋無結果"
                    break
                reason = "紅果搜尋 HTTP " + str(status)
                _LOG.warning("hongguo search revision=catalog-v3 HTTP=%d", status)
                if status in (401, 403, 429) or 300 <= status < 400:
                    allow_fetch = False
                    break
                if status not in (408, 500, 502, 503, 504):
                    break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                _LOG.warning("hongguo search revision=catalog-v3 network=%s", type(exc).__name__)
            except Exception as exc:
                reason = "紅果搜尋回應異常"
                _LOG.warning("hongguo search revision=catalog-v3 invalid response=%s", type(exc).__name__)
                # An HTML verification page or unknown response is not a reason to probe.
                allow_fetch = False
                break
            if attempt == 0 and not self._http_budget_exhausted():
                time.sleep(0.2)
            else:
                break
        return self._catalog_search_fallback(word, page, empty, reason, allow_fetch)

    def detailContent(self, ids):
        result = self._with_http_budget(DETAIL_HTTP_BUDGET, self._detail_content, ids)
        for item in result.get("list", []):
            self._remember_search_metadata(item)
        return result

    def _detail_content(self, ids):
        sid = str(ids[0] if isinstance(ids, (list, tuple)) and ids else ids or "").strip()
        if not re.fullmatch(r"\d+", sid):
            return {"list": []}

        title, pic, intro, remarks, raw_eps = "", "", "", "", []
        for attempt in range(3):
            if self._http_budget_exhausted():
                break
            try:
                ident = self._get_identity(fresh=(attempt > 0))
                vd_values = {
                    "aid": "8662", "app_name": "novelread", "version_code": "74532", "version_name": "7.4.5.32",
                    "update_version_code": "74532", "manifest_version_code": "74532", "os": "android", "ssmix": "a",
                    "channel": "update_64", "device_platform": "android", "device_type": "25053RT47C",
                    "device_brand": "Redmi", "os_version": "16", "os_api": "36", "ac": "wifi", "language": "zh",
                    "host_abi": "arm64-v8a", "iid": ident["iid"], "cdid": ident["cdid"], "device_id": ident["device_id"],
                }
                vd_payload = {
                    "series_id": sid,
                    "biz_param": {
                        "caller_scene": "single_col", "detail_page_version": 0, "from_video_id": "",
                        "need_all_video_definition": False, "need_mp4_align": False, "source": 4, "video_id_type": 1,
                    },
                }
                res = None
                for host in (READING_HOST, FQ_HOST_B):
                    if self._http_budget_exhausted():
                        break
                    try:
                        res = self._v5_post(f"{host}/novel/player/video_detail/v1/", vd_values, vd_payload, field21=312, timeout=8)
                        if res and res.get("data", {}).get("video_data", {}).get("video_list"):
                            break
                    except Exception:
                        continue
                vd = (res or {}).get("data", {}).get("video_data", {})
                title = str(vd.get("series_title") or "")
                pic = self._clean_url(vd.get("series_cover") or vd.get("cover_url"))
                intro = str(vd.get("series_intro") or "")
                cnt = vd.get("episode_cnt") or 0
                remarks = str(vd.get("episode_right_text") or (f"全{cnt}集" if cnt else ""))
                for idx, ep in enumerate(vd.get("video_list") or [], 1):
                    vid = str(ep.get("vid") or "")
                    ep_num = ep.get("vid_index") or idx
                    if vid:
                        raw_eps.append((ep_num, vid))
                if raw_eps:
                    break
            except Exception:
                continue

        is_web_only = False
        if not raw_eps:
            for web_url in (f"{SITE}/detail?series_id={quote(sid)}", f"{SITE}/player/{quote(sid)}"):
                try:
                    data = self._router_data(web_url)
                    loader = data.get("loaderData", {})
                    sd = (loader.get("detail_page") or {}).get("seriesDetail") or (loader.get("player_(id)/page") or {}).get("seriesDetail") or {}
                    title = title or str(sd.get("series_name") or sd.get("series_title") or "")
                    pic = pic or self._clean_url(sd.get("series_cover"))
                    intro = intro or str(sd.get("series_intro") or "")
                    cnt = sd.get("episode_cnt") or 0
                    remarks = remarks or str(sd.get("episode_right_text") or (f"全{cnt}集" if cnt else ""))
                    for idx, vid in enumerate(sd.get("vid_list") or [], 1):
                        raw_eps.append((idx, str(vid)))
                    if raw_eps:
                        is_web_only = True
                        break
                except Exception:
                    continue
            if not raw_eps:
                return {"list": []}

        qualities = []
        if is_web_only:
            qualities = ["360P"]
        else:
            try:
                streams = self._resolve_app_v5_list(raw_eps[0][1], "1004")
                for st in streams:
                    if st["quality"] not in qualities:
                        qualities.append(st["quality"])
            except Exception:
                pass
            if not qualities:
                qualities = list(DEFAULT_QUALITIES)
            qualities.sort(key=_quality_score, reverse=True)

        play_from = "$$$".join(qualities)
        play_url = "$$$".join(
            "#".join(f"第{ep_num}集${sid}:{vid}:{ep_num}:{q}" for ep_num, vid in raw_eps)
            for q in qualities
        )

        return {"list": [{
            "vod_id": sid,
            "vod_name": title or f"短劇 {sid}",
            "vod_pic": pic,
            "vod_remarks": remarks,
            "vod_content": intro,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }]}

    def _resolve_app_v5_list(self, vid: str, content_type: str = "1004") -> list:
        last_err = None
        for attempt in range(4):
            if self._http_budget_exhausted():
                raise TimeoutError("HTTP operation budget exhausted")
            ident = self._get_identity(fresh=(attempt > 0))
            open_pairs = {
                "device_platform": "android", "os": "android", "ssmix": "a", "cdid": ident["cdid"],
                "channel": "update_64", "aid": "8662", "app_name": "novelread",
                "version_code": "74332", "version_name": "7.4.3.32",
                "manifest_version_code": "74332", "update_version_code": "74332",
                "resolution": "1280*2772", "dpi": "520", "device_type": "25053RT47C", "device_brand": "Redmi",
                "language": "zh", "os_api": "36", "os_version": "16", "ac": "wifi", "host_abi": "arm64-v8a",
                "dragon_device_type": "phone", "pv_player": "74332", "compliance_status": "0",
                "need_personal_recommend": "1", "player_so_load": "1", "is_android_pad_screen": "0",
                "iid": ident["iid"], "device_id": ident["device_id"],
            }
            biz_open = {
                "detail_page_version": 0, "device_level": 1, "disable_digg_stat": False,
                "disable_video_relate_book": False, "need_all_video_definition": True,
                "need_mp4_align": False, "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
            }
            routes = [
                ("post", f"{READING_HOST}/novel/player/multi_video_model/player/v1", open_pairs,
                 {"biz_param": biz_open, "mixed_video_id_map": {content_type: [vid]}, "dr_scene": "player"}, 369),
                ("post", f"{FQ_HOST_A}/novel/player/multi_video_model/player/v1", open_pairs,
                 {"biz_param": biz_open, "mixed_video_id_map": {content_type: [vid]}, "dr_scene": "player"}, 369),
                ("post", f"{FQ_HOST_B}/novel/player/multi_video_model/player/v1", open_pairs,
                 {"biz_param": biz_open, "mixed_video_id_map": {content_type: [vid]}, "dr_scene": "player"}, 369),
                ("post", f"{READING_HOST}/novel/player/multi_video_model/preload/v1", open_pairs,
                 {"biz_param": biz_open, "mixed_video_id_map": {content_type: [vid]}, "dr_scene": "preload"}, 369),
                ("get", f"{READING_HOST}/reading/bookapi/video_tab/multi_video_model/v1/",
                 {**open_pairs, "video_id": vid, "video_id_type": "0", "device_level": "1",
                  "need_all_video_definition": "1", "need_mp4_align": "0", "use_os_player": "0",
                  "video_platform": "1024", "source": "0", "from_video_id": ""}, None, 369),
            ]
            for method, base, vals, payload, f21 in routes:
                if self._http_budget_exhausted():
                    raise TimeoutError("HTTP operation budget exhausted")
                try:
                    res = self._v5_post(base, vals, payload, f21) if method == "post" else self._v5_get(base, vals)
                    data = res.get("data") or {}
                    entry = None
                    if isinstance(data, dict):
                        bucket = data.get(content_type) or data.get("1004")
                        if isinstance(bucket, dict):
                            entry = bucket.get(vid)
                        if not isinstance(entry, dict):
                            entry = data.get(vid) or data
                    model = (entry or {}).get("video_model")
                    if isinstance(model, str):
                        model = json.loads(model)
                    if not isinstance(model, dict):
                        continue
                    seed_b64 = model.get("key_seed") or (entry or {}).get("key_seed") or ""
                    seed = base64.b64decode(seed_b64) if seed_b64 else b""
                    vlist = model.get("video_list") or {}
                    items = list(vlist.values()) if isinstance(vlist, dict) else list(vlist)
                    out = []
                    for item in items:
                        meta = item.get("video_meta") or {}
                        vtype = str(meta.get("vtype") or item.get("vtype") or "").lower()
                        if vtype == "dash":
                            continue
                        raw_url = self._clean_url(item.get("main_url") or item.get("backup_url_1") or item.get("backup_url"))
                        if not raw_url:
                            continue
                        url = decrypt_spade_url(raw_url, seed) if seed else raw_url
                        spade_a = item.get("spade_a") or (item.get("encrypt_info") or {}).get("spade_a")
                        key = derive_content_key(spade_a) if spade_a else None
                        c_str = str(meta.get("codec_type") or item.get("codec_type") or "").lower()
                        codec = "hevc" if any(k in c_str for k in ("hevc", "hvc", "hev", "265", "bytevc1")) else "h264"
                        bitrate = int(meta.get("bitrate") or item.get("bitrate") or 0)
                        out.append({
                            "url": url, "key": key, "codec": codec, "ua": V5_UA,
                            "quality": _quality_label(item), "height": _item_dim(item), "bitrate": bitrate,
                        })
                    if out:
                        out.sort(key=lambda x: (x["key"] is None, x["height"], x["codec"] == "h264", x["bitrate"]), reverse=True)
                        return out
                except Exception as exc:
                    last_err = exc
        raise RuntimeError(f"App V5 取流失敗: {last_err}")

    def _resolve_app_v5(self, vid: str, content_type: str = "1004", quality: str = ""):
        streams = self._resolve_app_v5_list(vid, content_type)
        if quality:
            for st in streams:
                if st["quality"].upper() == quality.upper():
                    return st
        return streams[0]

    @staticmethod
    def _stream_headers(ua: str, referer: str = "") -> dict:
        hdr = {
            "User-Agent": ua,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Connection": "keep-alive",
        }
        if referer:
            hdr["Referer"] = referer
        return hdr

    def playerContent(self, flag, id, vipFlags=None):
        self._activate_media_cache(None)
        began = time.monotonic()
        result = self._with_http_budget(PLAYBACK_HTTP_BUDGET, self._player_content, flag, id, vipFlags)
        url = result.get("url") if isinstance(result, dict) else None
        route = "failed"
        if isinstance(url, str) and url:
            if self._proxy_base and url.startswith(self._proxy_base + "/"):
                route = "external_proxy"
            else:
                route = "direct"
                try:
                    if urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1"):
                        route = "loopback_proxy"
                except ValueError:
                    pass
        elapsed = int((time.monotonic() - began) * 1000)
        _LOG.warning("hongguo perf_revision=%s route=%s resolve_ms=%d",
                     PERF_REVISION, route, elapsed)
        self._record_latency("resolve_" + route, elapsed)
        return result

    @staticmethod
    def _validated_public_url(info):
        if not isinstance(info, dict):
            return ""
        base = info.get("base_resp")
        code = base.get("StatusCode", info.get("code", 0)) if isinstance(base, dict) else info.get("code", 0)
        if str(code or 0) != "0" or info.get("error") or any(info.get(k) for k in
                ("protectedPlayback", "protected_playback", "need_login", "need_pay", "is_drm", "drm", "is_encrypted")):
            return ""
        raw = info.get("main_url") or info.get("backup_url")
        if not isinstance(raw, str) or not raw or len(raw) > 8192 or re.search(r"[\s\\]", raw):
            return ""
        try:
            parsed = urlsplit(raw)
            host = (parsed.hostname or "").lower()
            if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
                    or parsed.port not in (None, 443)
                    or not any(host == d or host.endswith("." + d)
                               for d in ("qznovelvod.com", "fqnovelvod.com", "douyinvod.com"))):
                return ""
            expiry = info.get("url_expire")
            if expiry not in (None, "", 0, "0"):
                value = float(expiry)
                if not (time.time() + 5 < value < float("inf")):
                    return ""
        except (TypeError, ValueError):
            return ""
        return raw

    def _player_content(self, flag, id, vipFlags=None):
        raw_id = str(id or "")
        if raw_id.startswith("hg-cenc-v1:"):
            _, vid, codec, key_hex, b64_url = raw_id.split(":", 4)
            media_url = base64.b64decode(b64_url).decode("utf-8")
            self._streams[vid] = {
                "url": media_url,
                "key": bytes.fromhex(key_hex),
                "codec": codec,
                "ua": "okhttp/4.12.0",
            }
            proxy_url = f"{self.getProxyUrl()}&vid={vid}&t={int(time.time())}"
            return {"parse": 0, "url": proxy_url, "header": self._stream_headers("okhttp/4.12.0")}

        parts = raw_id.split(":")
        sid = parts[0] if len(parts) > 1 else ""
        vid = parts[1] if len(parts) > 1 else parts[0]
        ep_num = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        quality = parts[3] if len(parts) > 3 else str(flag or "")
        if re.fullmatch(r"v1_[A-Za-z0-9_-]{8,128}", vid):
            return {
                "parse": 0,
                "url": f"{SITE}/video/public/{vid}/360p.mp4",
                "header": self._stream_headers(WEB_UA, f"{SITE}/"),
            }
        if not re.fullmatch(r"\d+", vid):
            return {"parse": 0, "url": "", "msg": "無效的分集 ID"}

        if self._proxy_base:
            qs = urlencode({"vid": vid, "series_id": sid, "quality": quality})
            return {"parse": 0, "url": f"{self._proxy_base}/api/play?{qs}", "header": self._stream_headers(WEB_UA)}

        if quality.upper() == "360P":
            try:
                r = self._http("POST",
                    f"{SITE}/api/video/protected/fallback-play-info",
                    json={"item_id": vid},
                    headers={"User-Agent": WEB_UA, "Referer": f"{SITE}/", "Origin": SITE},
                    timeout=10, allow_redirects=False,
                )
                if r.status_code in (401, 403, 429, 451):
                    return {"parse": 0, "url": "", "msg": f"官網拒絕公開播放（HTTP {r.status_code}）"}
                if r.status_code == 200:
                    play_url = self._validated_public_url(r.json())
                    if play_url:
                        return {"parse": 0, "url": play_url,
                                "header": self._stream_headers(WEB_UA, f"{SITE}/")}
                    return {"parse": 0, "url": "", "msg": "官網公開播放網址無效或已過期"}
            except Exception:
                pass

        try:
            stream = self._resolve_app_v5(vid, "1004", quality)
            if not stream["key"]:
                return {"parse": 0, "url": stream["url"], "header": self._stream_headers(stream["ua"])}
            self._streams[vid] = stream
            proxy_url = f"{self.getProxyUrl()}&vid={vid}&t={int(time.time())}"
            return {"parse": 0, "url": proxy_url, "header": self._stream_headers(stream["ua"])}
        except Exception as exc:
            if sid and ep_num > 0:
                try:
                    data = self._router_data(f"{SITE}/detail?series_id={quote(sid)}")
                    vids = (data.get("loaderData", {}).get("detail_page") or {}).get("seriesDetail", {}).get("vid_list") or []
                    if ep_num <= len(vids) and re.fullmatch(r"v1_[A-Za-z0-9_-]{8,128}", str(vids[ep_num - 1])):
                        return {
                            "parse": 0,
                            "url": f"{SITE}/video/public/{vids[ep_num - 1]}/360p.mp4",
                            "header": self._stream_headers(WEB_UA, f"{SITE}/"),
                        }
                except Exception:
                    pass
            return {"parse": 0, "url": "", "msg": f"紅果解析失敗（{exc}）"}

    def _read_media_range(self, stream, start, end, timeout):
        if start < 0 or end < start:
            raise ValueError("invalid media range")
        wanted = end - start + 1
        last_exc = None
        for attempt in range(2):
            try:
                with self._http("GET", stream["url"], headers={
                    "User-Agent": stream["ua"],
                    "Range": f"bytes={start}-{end}",
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                    "Connection": "keep-alive",
                }, timeout=timeout, stream=True) as response:
                    response.raise_for_status()
                    if response.status_code == 206:
                        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""), re.I)
                        if not match:
                            raise ValueError("missing or invalid Content-Range")
                        first, last, total = map(int, match.groups())
                        if first != start or last != min(end, total - 1) or not first <= last < total:
                            raise ValueError("upstream media range mismatch")
                        expected = last - first + 1
                    elif response.status_code == 200 and start == 0:
                        total = int(response.headers.get("Content-Length") or 0)
                        if total <= 0:
                            raise ValueError("missing media length")
                        expected = min(wanted, total)
                    else:
                        raise ValueError("upstream did not honor media range")
                    result = bytearray()
                    for chunk in response.iter_content(chunk_size=min(128 * 1024, expected)):
                        if not chunk:
                            continue
                        result.extend(chunk[:expected - len(result)])
                        if len(result) == expected:
                            break
                    if len(result) != expected:
                        raise ValueError("truncated media range")
                    return bytes(result), total
            except Exception as exc:
                last_exc = exc
                self._discard_http_session()
                if attempt == 0:
                    time.sleep(0.2)
        raise last_exc

    def _activate_media_cache(self, stream):
        with self._media_cache_lock:
            if self._cache_stream is stream:
                return self._cache_generation
            self._cache_generation += 1
            self._cache_stream = stream
            self._initial_range = None
            self._ahead_range = None
            self._last_media_end = None
            self._sequential_reads = 0
            return self._cache_generation

    def _fresh_ahead_locked(self, stream):
        entry = self._ahead_range
        if entry is None or entry[0] is not stream:
            return None
        if time.monotonic() >= entry[3]:
            self._ahead_range = None
            return None
        return entry

    def _read_with_initial_range(self, stream, start, end, total):
        with self._media_cache_lock:
            prefix = self._initial_range
            ahead = self._fresh_ahead_locked(stream)
        data = b""
        if prefix is not None and prefix[0] is stream and start < len(prefix[1]):
            data = prefix[1][start:min(end + 1, len(prefix[1]))]
        next_start = start + len(data)
        if ahead is not None and ahead[1] <= next_start < ahead[1] + len(ahead[2]):
            offset = next_start - ahead[1]
            data += ahead[2][offset:offset + end - next_start + 1]
        next_start = start + len(data)
        if next_start <= end:
            remaining, actual_total = self._read_media_range(stream, next_start, end, 25)
            if actual_total != total:
                raise ValueError("media length changed")
            data += remaining
        return data

    def _fill_ahead(self, stream, generation, first, total):
        stop = min(first + READ_AHEAD_SIZE, total)
        position = first
        try:
            while position < stop:
                with self._media_cache_lock:
                    if generation != self._cache_generation or self._cache_stream is not stream:
                        return
                    if self._foreground_reads:
                        return
                    if self._last_media_end is not None and position <= self._last_media_end:
                        position = self._last_media_end + 1
                        continue
                end = min(position + SEG_SIZE, stop) - 1
                data, actual_total = self._read_media_range(stream, position, end, READ_AHEAD_TIMEOUT)
                if actual_total != total or len(data) != end - position + 1:
                    return
                with self._media_cache_lock:
                    if generation != self._cache_generation or self._cache_stream is not stream:
                        return
                    entry = self._fresh_ahead_locked(stream)
                    if entry is not None and entry[1] + len(entry[2]) == position:
                        joined = entry[2] + data
                        trim = max(0, len(joined) - READ_AHEAD_SIZE)
                        self._ahead_range = (stream, entry[1] + trim, joined[trim:],
                                             time.monotonic() + READ_AHEAD_TTL)
                    else:
                        self._ahead_range = (stream, position, data, time.monotonic() + READ_AHEAD_TTL)
                position = end + 1
        except Exception:
            return
        finally:
            session = getattr(self._http_local, "session", None)
            if session is not None and threading.current_thread() is self._ahead_worker:
                session.close()
                self._http_local.session = None

    def _note_media_read(self, stream, generation, start, end, total):
        if end - start + 1 < INITIAL_RANGE_SIZE:
            return
        with self._media_cache_lock:
            if self._cache_stream is not stream or self._cache_generation != generation:
                return
            previous = self._last_media_end
            if previous is not None and start != previous + 1:
                if start <= previous and end >= previous:
                    self._last_media_end = max(previous, end)
                    return
                self._cache_generation += 1
                self._ahead_range = None
                self._last_media_end = end
                self._sequential_reads = 1
                return
            self._last_media_end = end
            self._sequential_reads += 1
            if previous is None and start != 0:
                return
            if self._sequential_reads < READ_AHEAD_MIN_SEQUENTIAL or self._foreground_reads:
                return
            if self._ahead_worker is not None and self._ahead_worker.is_alive():
                return
            first = end + 1
            entry = self._fresh_ahead_locked(stream)
            if entry is not None and entry[1] <= first <= entry[1] + len(entry[2]):
                available = entry[1] + len(entry[2]) - first
                if available >= WARM_SEG_SIZE:
                    return
                first += available
            if first >= total:
                return
            worker = threading.Thread(target=self._fill_ahead,
                                      args=(stream, self._cache_generation, first, total),
                                      name="hongguo-read-ahead", daemon=True)
            self._ahead_worker = worker
            worker.start()

    def _segment_limit(self, stream, rng, cold):
        match = re.fullmatch(r"bytes=(\d+)-", rng.strip(), re.I)
        if not rng:
            start = 0
        elif match:
            start = int(match.group(1))
        else:
            return SEG_SIZE
        if cold and start == 0:
            return STARTUP_SEG_SIZE
        with self._media_cache_lock:
            entry = self._fresh_ahead_locked(stream)
            if entry is not None and entry[1] <= start and start + WARM_SEG_SIZE <= entry[1] + len(entry[2]):
                return WARM_SEG_SIZE
        return SEG_SIZE

    @staticmethod
    def _requested_range(rng, total, limit=SEG_SIZE):
        if not rng:
            return 0, min(limit - 1, total - 1)
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip(), re.I)
        if not match:
            return total, total - 1
        first, last = match.groups()
        if not first:
            if not last or int(last) <= 0:
                return total, total - 1
            start = max(0, total - int(last))
            return start, min(start + limit - 1, total - 1)
        start = int(first)
        end = int(last) if last else total - 1
        return start, min(end, start + limit - 1, total - 1)

    @staticmethod
    def _initial_read_size(rng):
        if not rng:
            return STARTUP_SEG_SIZE
        match = re.fullmatch(r"bytes=0+-(\d*)", rng.strip(), re.I)
        if not match:
            return INITIAL_RANGE_SIZE
        end = match.group(1)
        if not end:
            return STARTUP_SEG_SIZE
        return min(SEG_SIZE, max(INITIAL_RANGE_SIZE, int(end) + 1))

    def localProxy(self, param):
        vid = str((param or {}).get("vid") or "")
        stream = self._streams.get(vid)
        if not stream:
            return [404, "text/plain", "stream not found"]
        generation = self._activate_media_cache(stream)
        rng = str(param.get("range") or param.get("Range") or "")
        cold = "prepared" not in stream
        began = time.monotonic()
        head_ms = 0
        range_ms = 0
        foreground = True
        with self._media_cache_lock:
            self._foreground_reads += 1
        try:
            if cold:
                head, total = self._read_media_range(stream, 0, self._initial_read_size(rng) - 1, 20)
                initial = head
                cur, moov_end = 0, None
                while cur + 8 <= len(head):
                    b_sz = struct.unpack_from(">I", head, cur)[0]
                    b_typ = head[cur + 4:cur + 8]
                    if b_sz == 1 and cur + 16 <= len(head):
                        b_sz = struct.unpack_from(">Q", head, cur + 8)[0]
                    if b_sz < 8:
                        break
                    if b_typ == b"moov":
                        moov_end = cur + b_sz
                        break
                    cur += b_sz
                if not moov_end:
                    raise ValueError("moov box not found in initial header")
                if moov_end > len(head):
                    extra, actual_total = self._read_media_range(stream, len(head), moov_end - 1, 20)
                    if actual_total != total:
                        raise ValueError("media length changed")
                    head += extra
                hdr_bytes, samples = prepare_cenc_header(head[:moov_end], stream["key"], stream["codec"])
                stream["prepared"] = (total, hdr_bytes, samples)
                with self._media_cache_lock:
                    if self._cache_stream is stream and self._cache_generation == generation:
                        self._initial_range = (stream, initial)
                head_ms = int((time.monotonic() - began) * 1000)

            total, hdr_bytes, samples = stream["prepared"]
            start, end = self._requested_range(rng, total, self._segment_limit(stream, rng, cold))

            if start >= total or end < start:
                return [416, "text/plain", "invalid media range", {"Content-Range": f"bytes */{total}"}]
            range_began = time.monotonic()
            seg = self._read_with_initial_range(stream, start, end, total)
            range_ms = int((time.monotonic() - range_began) * 1000)
            dec = decrypt_partial(seg, start, stream["key"], hdr_bytes, samples)
            if cold:
                elapsed = int((time.monotonic() - began) * 1000)
                _LOG.warning("hongguo first_range header_ms=%d range_ms=%d total_ms=%d bytes=%d",
                             head_ms, range_ms, elapsed, len(seg))
                self._record_latency("first_range", elapsed)
            with self._media_cache_lock:
                self._foreground_reads -= 1
                foreground = False
            self._note_media_read(stream, generation, start, end, total)
            return [206, "video/mp4", dec, {
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(dec)),
                "Connection": "keep-alive",
            }]
        except Exception as exc:
            if cold:
                _LOG.warning("hongguo first_range failed elapsed_ms=%d error_type=%s",
                             int((time.monotonic() - began) * 1000), type(exc).__name__)
            return [502, "text/plain", f"proxy error: {exc}"]
        finally:
            if foreground:
                with self._media_cache_lock:
                    self._foreground_reads -= 1
