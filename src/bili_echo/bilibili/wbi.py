"""B站 Web WBI 动态签名实现（依据 bilibili-API-collect 规范）。"""

from __future__ import annotations

import hashlib
import time
import urllib.parse
from typing import Any

import httpx

MIXIN_KEY_ENC_TAB: list[int] = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]


def build_mixin_key(img_key: str, sub_key: str) -> str:
    """按 64 位置换表拼接并截取前 32 位 mixin_key。"""
    orig = img_key + sub_key
    return "".join(orig[i] for i in MIXIN_KEY_ENC_TAB if i < len(orig))[:32]


def sign_wbi_params(params: dict[str, Any], img_key: str, sub_key: str, wts: int | None = None) -> dict[str, str]:
    """对请求参数计算 wts 与 w_rid 签名。"""
    mixin_key = build_mixin_key(img_key, sub_key)
    curr_time = int(wts if wts is not None else time.time())
    signed: dict[str, str] = {}
    for k, v in params.items():
        clean_v = "".join(ch for ch in str(v) if ch not in "!'()*")
        signed[str(k)] = clean_v
    signed["wts"] = str(curr_time)

    ordered = dict(sorted(signed.items()))
    query = urllib.parse.urlencode(ordered)
    w_rid = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    ordered["w_rid"] = w_rid
    return ordered


class WbiSigner:
    """带本地缓存的 WBI 签名器，避免频繁请求 /nav。"""

    def __init__(self, ttl_seconds: int = 3600 * 6) -> None:
        self.ttl_seconds = ttl_seconds
        self._img_key: str = ""
        self._sub_key: str = ""
        self._fetched_at: float = 0.0

    async def get_keys(self, client: httpx.AsyncClient) -> tuple[str, str]:
        now = time.time()
        if self._img_key and self._sub_key and (now - self._fetched_at) < self.ttl_seconds:
            return self._img_key, self._sub_key

        resp = await client.get("https://api.bilibili.com/x/web-interface/nav")
        resp.raise_for_status()
        payload = resp.json()
        wbi_img = (payload.get("data") or {}).get("wbi_img") or {}
        img_url = str(wbi_img.get("img_url") or "")
        sub_url = str(wbi_img.get("sub_url") or "")
        if not img_url or not sub_url:
            raise RuntimeError("无法从 B站 /nav 获取 WBI 密钥")

        self._img_key = img_url.rsplit("/", 1)[-1].split(".")[0]
        self._sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0]
        self._fetched_at = now
        return self._img_key, self._sub_key

    async def sign(self, client: httpx.AsyncClient, params: dict[str, Any]) -> dict[str, str]:
        img_key, sub_key = await self.get_keys(client)
        return sign_wbi_params(params, img_key, sub_key)
