"""Dispatch the two public tools onto YMGal's fixed read-only endpoints."""

import re
from datetime import date

from . import views
from .client import YmgalClient

SEARCH = "/open/archive/search-game"
GAMES = "/open/archive/game"
PAGE_SIZE = 10
ARCHIVE_KEYS = {"game": "gid", "organization": "orgId", "character": "cid", "person": "pid"}


class QueryError(ValueError):
    """A local input error that is safe to show to the model."""


def integer(value, name, low, high):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is not int or not low <= value <= high:
        raise QueryError(f"{name} 必须是 {low} 至 {high} 的整数。")
    return value


def archive_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) > 2**63 - 1:
        raise QueryError("档案 ID 必须是十进制正整数字符串，请使用搜索结果中的 ID。")
    return value


def date_range(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.\.[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise QueryError("日期范围格式为 YYYY-MM-DD..YYYY-MM-DD。")
    try:
        start, end = map(date.fromisoformat, value.split(".."))
    except ValueError:
        raise QueryError("日期不存在。") from None
    if not 1980 < start.year <= date.today().year + 5 or not 0 <= (end - start).days <= 49:
        raise QueryError("起始年份须在 1980 年之后、不超过未来五年；范围按首尾在内计 1 至 50 天。")
    return {"releaseStartDate": start.isoformat(), "releaseEndDate": end.isoformat()}


def list_result(kind, items, page, has_next, total=None):
    result = {"items": views.rows(kind, items), "page": page, "hasNext": has_next}
    if total is not None:
        result["total"] = total
    return result


class Catalog:
    def __init__(self, client: YmgalClient):
        self.client = client

    async def lookup(self, mode, value, page=1, similarity=90):
        page = integer(page, "page", 1, 2**31 - 1)
        if not isinstance(mode, str) or not isinstance(value, str):
            raise QueryError("mode 和 value 必须为字符串。")
        value = value.strip()
        requested_id = None
        if mode in ("search", "exact"):
            if not value or len(value) > 95:
                raise QueryError("请输入 1 至 95 个字符的游戏名或别名。")
            if mode == "search":
                data = await self.client.get(SEARCH, {"keyword": value, "mode": "list", "pageNum": page, "pageSize": PAGE_SIZE})
                if not isinstance(data, dict) or not isinstance(data.get("result"), list):
                    raise ValueError("invalid search response")
                return list_result("game", data["result"], page, data.get("hasNext"), data.get("total"))
            similarity = integer(similarity, "similarity", 50, 99)
            data = await self.client.get(SEARCH, {"keyword": value, "mode": "accurate", "similarity": similarity})
            mode = "game"
        elif mode in ARCHIVE_KEYS:
            requested_id = archive_id(value)
            data = await self.client.get("/open/archive", {ARCHIVE_KEYS[mode]: requested_id})
        else:
            raise QueryError("lookup 模式应为 search、exact、game、character、person 或 organization。")
        record = views.archive(mode, data, page)
        if requested_id is not None and record['id'] != requested_id:
            raise ValueError('unexpected archive ID')
        return record

    async def browse(self, mode, value="", page=1):
        page = integer(page, "page", 1, 2**31 - 1)
        if not isinstance(value, str) or not isinstance(mode, str):
            raise QueryError("mode 和 value 必须为字符串。")
        value = value.strip()
        if mode in ("news", "column"):
            if value:
                raise QueryError("资讯与专栏仅支持翻页；value 请留空。")
            data = await self.client.get("/open/topic/" + mode, {"page": page})
            if not isinstance(data, list):
                raise ValueError("invalid topic response")
            # This endpoint doesn't report totals. A full page isn't proof of another.
            return list_result("topic", data[:PAGE_SIZE], page, False if len(data) < PAGE_SIZE else None)
        if mode == "random":
            if page != 1 or (value and not re.fullmatch(r"(?:[1-9]|10)", value)):
                raise QueryError("随机游戏数量为 1 至 10，不支持翻页。")
            data = await self.client.get("/open/archive/random-game", {"num": int(value or "1")}, cache=False)
        elif mode == "organization":
            data = await self.client.get(GAMES, {"orgId": archive_id(value)})
        elif mode == "releases":
            data = await self.client.get(GAMES, date_range(value))
        else:
            raise QueryError("browse 模式应为 organization、releases、random、news 或 column。")
        if not isinstance(data, list):
            raise ValueError("invalid games response")
        start = (page - 1) * PAGE_SIZE
        return list_result("game", data[start:start + PAGE_SIZE], page, start + PAGE_SIZE < len(data), len(data))
