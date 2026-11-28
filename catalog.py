"""Translate the two public tools into fixed, read-only VNDB Kana queries."""

import random
import re
from datetime import date

from . import views


PAGE_SIZE = 10
_ENDPOINTS = {"game": "vn", "release": "release", "organization": "producer", "person": "staff", "character": "character"}
_SUMMARY = {
    "game": "title,alttitle,titles{lang,title},released,olang,languages,platforms,rating,votecount",
    "release": "title,alttitle,released,minage,platforms,languages.lang",
    "organization": "name,original,lang,type", "person": "name,original,lang,gender,ismain", "character": "name,original",
}
_EXTRA = {
    "game": ("image.url,screenshots.url,description,aliases,titles{latin,official,main},"
             "devstatus,length,length_minutes,length_votes,average,developers{id,name,original},"
             "relations{id,title,relation,relation_official},tags{id,name,spoiler,lie,rating},"
             "staff{id,name,original,role},va.character{id,name,original},va.staff{id,name,original}"),
    "release": ("notes,patch,official,freeware,has_ero,voiced,engine,images{url,type},languages{title,mtl,main},"
                "producers{id,name,developer,publisher},vns{id,title,rtype},media{medium,qty}"),
    "organization": "description,aliases", "person": "description,aliases{name,latin,ismain}",
    "character": ("description,image.url,aliases,blood_type,age,height,weight,birthday,sex,gender,"
                  "traits{id,name,group_name,spoiler,lie},vns{id,title,role,spoiler}"),
}
_LANGUAGES = frozenset(("ar eu be bg bs ca ck zh zh-Hans zh-Hant hr cs da nl en eo et fi fr gl de el he hi hu ga "
                        "id it iu ja kk ko la lv lt mk ms ne no fa pl pt-br pt-pt ro ru gd sr sk sl es sv ta th tr uk ur vi").split())


class QueryError(ValueError):
    """Local input or empty-ID result, safe to present to the user."""


def _inputs(mode, value, page):
    if not isinstance(mode, str) or not isinstance(value, str):
        raise QueryError("mode 和 value 必须为字符串。")
    if isinstance(page, float) and page.is_integer():
        page = int(page)
    if type(page) is not int or not 1 <= page <= 1000:
        raise QueryError("page 必须为 1 至 1000 的整数。")
    value = value.strip()
    if len(value) > 120 or not all(ch.isprintable() for ch in value):
        raise QueryError("请输入不超过 120 字符的名称或参数。")
    return value, page


def _valid_id(value, kind):
    return re.fullmatch(views.PREFIXES[kind] + r"[1-9][0-9]{0,9}", value) is not None


def _dates(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.\.[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise QueryError("日期范围格式为 YYYY-MM-DD..YYYY-MM-DD。")
    try:
        start, end = map(date.fromisoformat, value.split(".."))
    except ValueError:
        raise QueryError("日期不存在。") from None
    if not 0 <= (end - start).days < 50:
        raise QueryError("日期范围按首尾在内计 1 至 50 天。")
    return ["and", ["released", ">=", start.isoformat()], ["released", "<=", end.isoformat()]]


def _unpack(data, maximum):
    if not isinstance(data, dict) or not isinstance(data.get("results"), list) or type(data.get("more")) is not bool:
        raise ValueError("invalid VNDB response")
    items = data["results"]
    if len(items) > maximum or any(not isinstance(item, dict) for item in items):
        raise ValueError("invalid VNDB records")
    return items, data["more"]


class Catalog:
    def __init__(self, client):
        self.client = client

    async def _list(self, mode, predicate, page, sort, *, reverse=False, covers=False, cast_for=None):
        fields = _SUMMARY[mode] + (",image.url" if covers else "")
        if cast_for:
            fields += ",vns{id,role,spoiler}"
        query = {"filters": predicate, "fields": fields, "page": page, "results": PAGE_SIZE,
                 "sort": sort, "reverse": reverse}
        items, more = _unpack(await self.client.query(_ENDPOINTS[mode], query), PAGE_SIZE)
        records = []
        for item in items:
            record = views.summary(mode, item, images=covers)
            if cast_for:
                roles = views.cast_roles(item, cast_for)
                if not roles:
                    continue
                record["roles"] = roles
            records.append(record)
        return {"items": records, "page": page, "hasNext": more}

    async def lookup(self, mode, value, page=1):
        value, page = _inputs(mode, value, page)
        if mode not in _ENDPOINTS:
            raise QueryError("查询类型应为 game、character、person、organization 或 release。")
        if not value or "://" in value or value.startswith("//"):
            raise QueryError("请输入名称或带前缀的 VNDB ID，不接受网址。")
        if not re.fullmatch(r"[vpcsr][0-9]+", value.lower()):
            return await self._list(mode, ["search", "=", value], page, "searchrank")
        identifier = value.lower()
        if not _valid_id(identifier, mode):
            raise QueryError(f"该类型需要 {views.PREFIXES[mode]} 开头的 VNDB ID。")
        predicate = ["id", "=", identifier]
        if mode == "person":
            predicate = ["and", predicate, ["ismain", "=", 1]]
        query = {"filters": predicate, "fields": _SUMMARY[mode] + "," + _EXTRA[mode], "results": 1}
        items, _ = _unpack(await self.client.query(_ENDPOINTS[mode], query), 1)
        if not items:
            raise QueryError(f"未找到 VNDB 条目 {identifier}。")
        if items[0].get("id") != identifier:
            raise ValueError("VNDB returned a different identifier")
        return views.detail(mode, items[0], page)

    async def browse(self, mode, value="", page=1):
        value, page = _inputs(mode, value, page)
        if mode == "organization":
            if not _valid_id(value.lower(), "organization"):
                raise QueryError("厂商作品需要 p 开头的 VNDB 厂商 ID。")
            return await self._list("game", ["developer", "=", ["id", "=", value.lower()]], page, "title", covers=True)
        if mode == "releases":
            return await self._list("release", _dates(value), page, "released")
        if mode in ("characters", "versions"):
            identifier = value.lower()
            if not _valid_id(identifier, "game"):
                raise QueryError("角色或发行版本列表需要 v 开头的 VNDB 游戏 ID。")
            predicate = ["vn", "=", ["id", "=", identifier]]
            if mode == "characters":
                return await self._list("character", predicate, page, "name", cast_for=identifier)
            return await self._list("release", predicate, page, "released")
        if mode == "rating":
            if value and value not in _LANGUAGES:
                raise QueryError("请输入 VNDB 语言代码，如 ja、en、zh-Hans，或留空。")
            predicate = ["votecount", ">", 0]
            if value:
                predicate = ["and", predicate, ["lang", "=", value]]
            return await self._list("game", predicate, page, "rating", reverse=True, covers=True)
        if mode == "random":
            if page != 1 or (value and not re.fullmatch(r"[1-9]|10", value)):
                raise QueryError("随机游戏数量为 1 至 10，不支持翻页。")
            return await self._random(int(value or "1"))
        raise QueryError("浏览类型应为 organization、characters、versions、releases、random 或 rating。")

    async def _random(self, count):
        # No native random VN sort: fetch a cached upper bound, then start at a random ID.
        top, _ = _unpack(await self.client.query("vn", {"fields": "id", "sort": "id", "reverse": True, "results": 1}), 1)
        result = {"items": [], "page": 1, "hasNext": False}
        if not top:
            return result
        last = top[0].get("id")
        if not isinstance(last, str) or not _valid_id(last, "game"):
            raise ValueError("invalid maximum VN identifier")
        pivot = f"v{random.randint(1, int(last[1:]))}"
        for operator in (">=", "<"):  # Wrap at most once if near the end of the database.
            need = count - len(result["items"])
            query = {"filters": ["id", operator, pivot], "sort": "id", "fields": _SUMMARY["game"] + ",image.url", "results": need}
            items, _ = _unpack(await self.client.query("vn", query, cache=False), need)
            result["items"].extend(views.summary("game", item, images=True) for item in items)
            if len(result["items"]) == count:
                break
        return result
