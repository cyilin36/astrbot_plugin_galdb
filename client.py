"""Anonymous, read-only client for the VNDB Kana API."""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict, deque
from copy import deepcopy
from email.utils import parsedate_to_datetime
from time import monotonic, time

import httpx


_BASE = "https://api.vndb.org/kana/"
_ENDPOINTS = frozenset({"vn", "character", "staff", "producer", "release"})
_CACHE_TTL = 120
_CACHE_LIMIT = 128
_WINDOW = 300
_REQUEST_LIMIT = 200
_LIMIT_MESSAGE = "VNDB 请求过于频繁，请稍后再试。"


class ApiError(Exception):
    """Display-safe failure; code is an HTTP status when known."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def _cooldown(value: str | None) -> float:
    if value:
        try:
            seconds = int(value) if value.isascii() and value.isdecimal() else (
                parsedate_to_datetime(value).timestamp() - time()
            )
            return max(1, min(seconds, 86400))
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return 60


class VndbClient:
    def __init__(self):
        self._http = httpx.AsyncClient(
            base_url=_BASE, timeout=10.0, follow_redirects=False, trust_env=False,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        self._lock = asyncio.Lock()
        self._closed = False
        self._blocked_until = 0.0
        self._requests: deque[float] = deque()
        self._cache: OrderedDict[tuple[str, bytes], tuple[float, dict]] = OrderedDict()

    def _reserve_request(self, now: float) -> None:
        while self._requests and self._requests[0] <= now - _WINDOW:
            self._requests.popleft()
        if now < self._blocked_until or len(self._requests) >= _REQUEST_LIMIT:
            raise ApiError(_LIMIT_MESSAGE, 429)
        self._requests.append(now)

    async def _fetch(self, endpoint: str, content: bytes) -> dict:
        try:
            response = await self._http.post(endpoint, content=content)
        except httpx.TimeoutException:
            raise ApiError("VNDB 请求超时，请稍后再试。") from None
        except (httpx.RequestError, httpx.InvalidURL):
            raise ApiError("暂时无法连接 VNDB，请稍后再试。") from None

        status = response.status_code
        if status == 429:
            self._blocked_until = monotonic() + _cooldown(response.headers.get("Retry-After"))
            raise ApiError(_LIMIT_MESSAGE, status)
        if not response.is_success:
            raise ApiError("VNDB 查询失败，请稍后再试。", status)
        try:
            data = response.json()
        except (ValueError, RecursionError):
            data = None
        if not (isinstance(data, dict) and isinstance(data.get("more"), bool)
                and isinstance(data.get("results"), list)
                and all(isinstance(item, dict) for item in data["results"])):
            raise ApiError("VNDB 返回了无效的数据。")
        return data

    async def query(self, endpoint: str, payload: dict, *, cache: bool = True) -> dict:
        """Return the Kana result envelope. cache=False bypasses reads and writes."""
        if not isinstance(endpoint, str) or endpoint not in _ENDPOINTS:
            raise ApiError("不支持的 VNDB 接口。")
        if not isinstance(payload, dict):
            raise ApiError("无效的 VNDB 查询参数。")
        try:
            # Snapshot before awaiting; the exact bytes on the wire also key the cache.
            content = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                 allow_nan=False).encode("ascii")
        except (ValueError, TypeError, RecursionError):
            raise ApiError("无效的 VNDB 查询参数。") from None
        key = (endpoint, content)
        async with self._lock:
            if self._closed:
                raise ApiError("VNDB 客户端已关闭。")
            now = monotonic()
            if cache and key in self._cache:
                expires, data = self._cache.pop(key)
                if expires > now:
                    self._cache[key] = (expires, data)
                    return deepcopy(data)
            self._reserve_request(now)
            data = await self._fetch(endpoint, content)
            if cache:
                self._cache[key] = (monotonic() + _CACHE_TTL, deepcopy(data))
                if len(self._cache) > _CACHE_LIMIT:
                    self._cache.popitem(last=False)
            return data

    async def close(self) -> None:
        async with self._lock:
            if not self._closed:
                await self._http.aclose()
                self._cache.clear()
                self._requests.clear()
                self._closed = True
