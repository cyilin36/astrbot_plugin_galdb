"""Serialized, read-only client for the YMGal public API."""

from __future__ import annotations

import asyncio
import logging
import re
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from email.utils import parsedate_to_datetime
from time import monotonic, time
from typing import Any

import httpx


_SITE = "https://www.ymgal.games"
_RANDOM = "/open/archive/random-game"
_PATHS = frozenset({
    "/open/archive", "/open/archive/search-game", "/open/archive/game", _RANDOM,
    "/open/topic/news", "/open/topic/column",
})
_CACHE_TTL = 120
_CACHE_LIMIT = 128


class ApiError(Exception):
    """Display-safe client failure; code is an HTTP/business code, when known."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


@contextmanager
def _private_request():
    # HTTPX logs the full URL (including the OAuth secret). Filter the originating
    # loggers, not the root logger: propagated records skip parent logger filters.
    active = ContextVar("ymgal_private_request", default=False)
    def visible(_record):
        return not active.get()

    names = ("httpx", "httpx._client", "httpcore.connection", "httpcore.http11",
             "httpcore.connection_pool", "httpcore.proxy")
    loggers = [logging.getLogger(name) for name in names]
    token = active.set(True)
    try:
        for logger in loggers:
            logger.addFilter(visible)
        yield
    finally:
        active.reset(token)
        for logger in loggers:
            logger.removeFilter(visible)


def _object(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise ApiError("月幕返回了无效的数据。")
    return body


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


class YmgalClient:
    def __init__(self, client_id: str = "ymgal", client_secret: str = "luna0327"):
        if not all(isinstance(v, str) and v.strip() for v in (client_id, client_secret)):
            raise ApiError("请同时提供有效的月幕客户端标识和密钥。")
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = httpx.AsyncClient(base_url=_SITE, timeout=10.0,
                                       follow_redirects=False, trust_env=False)
        self._lock = asyncio.Lock()
        self._closed = False
        self._token = ""
        self._blocked_until = 0.0
        self._cache: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()

    async def _request(self, path: str, params: httpx.QueryParams | dict,
                       headers: dict | None = None) -> httpx.Response:
        try:
            with _private_request():
                response = await self._http.get(path, params=params, headers=headers)
        except httpx.TimeoutException:
            raise ApiError("月幕请求超时，请稍后再试。") from None
        except (httpx.RequestError, httpx.InvalidURL):
            raise ApiError("暂时无法连接月幕，请稍后再试。") from None
        if response.status_code == 429:
            self._rate_limit(response)
        return response

    def _rate_limit(self, response: httpx.Response) -> None:
        self._blocked_until = monotonic() + _cooldown(response.headers.get("Retry-After"))
        raise ApiError("月幕请求过于频繁，请稍后再试。", 429)

    async def _authenticate(self) -> None:
        response = await self._request("/oauth/token", {
            "grant_type": "client_credentials", "client_id": self._client_id,
            "client_secret": self._client_secret, "scope": "public",
        })
        if not response.is_success:
            raise ApiError("月幕认证失败，请检查凭证或稍后再试。", response.status_code)
        body = _object(response)
        if body.get("code") == 429:
            self._rate_limit(response)
        token = body.get("access_token")
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise ApiError("月幕未返回有效令牌，请检查凭证。")
        self._token = token

    async def _fetch(self, path: str, params: httpx.QueryParams) -> Any:
        for attempt in range(2):
            if not self._token:
                await self._authenticate()
            response = await self._request(path, params, {
                "Accept": "application/json;charset=utf-8", "version": "1",
                "Authorization": "Bearer " + self._token,
            })
            if response.is_success:
                body = _object(response)
                code = body.get("code")
                if type(code) is not int:
                    raise ApiError("月幕返回了无效的状态码。")
                if code == 0 and body.get("success") is True:
                    data = body.get("data")
                    if not isinstance(data, (dict, list)):
                        raise ApiError("月幕返回了无效的数据。")
                    return data
            else:
                code = response.status_code
            if code == 429:
                self._rate_limit(response)
            if code == 401:
                self._token = ""
                if attempt == 0:
                    continue
                raise ApiError("月幕认证失效，请检查凭证或稍后再试。", 401)
            if code in (404, 614):
                raise ApiError("月幕未找到对应档案或不支持该查询参数。", code)
            if code == 403:
                raise ApiError("月幕拒绝了此查询的访问权限。", code)
            raise ApiError("月幕查询失败，请稍后再试。", code)

    async def get(self, path: str, params: dict, *, cache: bool = True) -> Any:
        """Return the unwrapped data. Random queries never use the success cache."""
        if not isinstance(path, str) or path not in _PATHS:
            raise ApiError("不支持的月幕接口。")
        query = httpx.QueryParams(params)
        use_cache = cache and path != _RANDOM
        key = (path, tuple(sorted(query.multi_items(), key=lambda item: item[0])))
        async with self._lock:
            if self._closed:
                raise ApiError("月幕客户端已关闭。")
            now = monotonic()
            if use_cache and key in self._cache:
                expires, data = self._cache.pop(key)
                if expires > now:
                    self._cache[key] = (expires, data)
                    return deepcopy(data)
            if self._blocked_until > now:
                raise ApiError("月幕请求过于频繁，请稍后再试。", 429)
            data = await self._fetch(path, query)
            if use_cache:
                self._cache[key] = (monotonic() + _CACHE_TTL, deepcopy(data))
                if len(self._cache) > _CACHE_LIMIT:
                    self._cache.popitem(last=False)
            return data

    async def close(self) -> None:
        """Close the shared pool once all in-flight work holding the lock finishes."""
        async with self._lock:
            if not self._closed:
                self._token = self._client_id = self._client_secret = ""
                self._cache.clear()
                await self._http.aclose()
                self._closed = True
