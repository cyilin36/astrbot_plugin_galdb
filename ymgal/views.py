"""Read-only, bounded projections of YMGal's public archive and topic data."""

from __future__ import annotations

import re
from urllib.parse import urlsplit


_SITE = "https://www.ymgal.games"
_IMAGE_HOSTS = frozenset({"store.ymgal.games", "cdn.ymgal.games"})
# (response wrapper, primary key, public archive URL prefix)
_ARCHIVES = {
    "game": ("game", "gid", "ga"),
    "organization": ("org", "orgId", "oa"),
    "character": ("character", "cid", "ca"),
    "person": ("person", "pid", "pa"),
}
_PAGE_SIZE = 4
_MAX_ROWS = 20  # Maximum search page size; other list endpoints are paged by the caller.
_MAX_ID = 2**63 - 1


def _object(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _get(obj, key, *aliases):
    for name in (key, *aliases):
        snake = re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()
        for spelling in (name, snake):
            value = obj.get(spelling)
            if value is not None and value != "":
                return value
    return None


def _text(value, limit):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("expected a text field")
    value = value.strip()
    return value[: limit - 1] + "…" if len(value) > limit else value or None


def _id(value):
    if value is None:
        return None
    if type(value) is int and 0 <= value <= _MAX_ID:
        return str(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        number = int(value)
        if number <= _MAX_ID:
            return str(number)
    raise ValueError("expected a non-negative int64 ID")


def _link(value, *, hosts=None, limit=512):
    """Do not allow URL parsers to disagree on the authority of a returned URL."""
    if not isinstance(value, str) or not 0 < len(value) <= limit:
        return None
    if "\\" in value or any(ch.isspace() or not ch.isprintable() for ch in value):
        return None
    try:
        url = urlsplit(value)
        if not url.hostname or url.username is not None or url.password is not None:
            return None
        if hosts is not None:
            if (url.scheme != "https" or url.hostname not in hosts
                    or url.netloc.lower() not in (url.hostname, url.hostname + ":443")
                    or not url.path.strip("/")):
                return None
        elif url.scheme not in {"http", "https"} or url.port == 0:
            return None
    except ValueError:
        return None
    return value


def safe_image(url: object) -> str | None:
    """Normalize the relative cover path returned by random-game as well as CDN URLs."""
    if isinstance(url, str) and re.fullmatch(
        r"/?archive/main/[A-Fa-f0-9]{2}/[A-Fa-f0-9]{32}\.(?:webp|jpg|jpeg|png|gif)", url
    ):
        url = "https://cdn.ymgal.games/" + url.lstrip("/")
    return _link(url, hosts=_IMAGE_HOSTS, limit=1024)


def _fields(source, *keys, limit=100):
    result = {}
    for key in keys:
        value = _get(source, key)
        if value is None:
            continue
        if key in {"publisher", "author", "developerId", "orgId", "sid", "pid", "cid", "cvId", "id"}:
            value = _id(value)
        elif isinstance(value, str):
            value = _text(value, limit)
        elif type(value) not in (bool, int, float):
            raise ValueError(f"{key} must be a scalar")
        if value is not None:
            result[key] = value
    return result


def _base(obj, kind, key, *aliases):
    identifier = _id(_get(obj, key, *aliases))
    name = _text(_get(obj, "title" if kind == "topic" else "name", "chineseName"), 140)
    if identifier is None or not name:
        raise ValueError(f"{kind} is missing an ID or name")
    if kind == "topic":
        url = _link(_get(obj, "topicUrl"), hosts={"www.ymgal.games"}) or f"{_SITE}/co/article/{identifier}"
    else:
        url = f"{_SITE}/{_ARCHIVES[kind][2]}{identifier}"
    return {"id": identifier, "name": name, "url": url, "mainImg": safe_image(_get(obj, "mainImg"))}


def _mapped(mapping, identifier):
    if identifier is None:
        return None
    entry = mapping.get(identifier, mapping.get(int(identifier)))
    if entry is None:
        return None
    return _text(_get(_object(entry, "mapping entry"), "name", "chineseName"), 100)


def _relation(section, obj, cids, pids):
    if section == "extensionName":
        return _fields(obj, "name", "type", "desc")
    if section == "moreEntry":
        return _fields(obj, "key", "value", limit=180)
    if section == "website":
        record = _fields(obj, "title")
        url = _link(_get(obj, "link"))
        if url:
            record["link"] = url
        return record
    if section == "releases":
        record = _fields(obj, "id", "releaseName", "platform", "releaseDate", "releaseLanguage", "restrictionLevel", "country")
        url = _link(_get(obj, "relatedLink"))
        if url:
            record["relatedLink"] = url
        return record
    if section == "staff":
        record = _fields(obj, "sid", "pid", "empName", "jobName")
        desc = _text(_get(obj, "empDesc", "desc"), 160)
        if desc:
            record["empDesc"] = desc
        name = _mapped(pids, record.get("pid"))
        if name:
            record["personName"] = name
        return record
    record = _fields(obj, "cid", "characterPosition")
    cv_id = _id(_get(obj, "cvId", "cvid"))
    if cv_id is not None:
        record["cvId"] = cv_id
    for key, name in (("name", _mapped(cids, record.get("cid"))), ("cvName", _mapped(pids, cv_id))):
        if name:
            record[key] = name
    return record


def archive(kind: str, data: dict, page: int = 1) -> dict:
    """Project one business data object; page each relation independently, from 1."""
    if not isinstance(kind, str) or kind not in _ARCHIVES:
        raise ValueError("unknown archive kind")
    if type(page) is not int or page < 1:
        raise ValueError("page must be a positive integer")
    wrapper, key, _ = _ARCHIVES[kind]
    data = _object(data, "data")
    obj = _object(_get(data, wrapper, kind), wrapper)
    result = _base(obj, kind, key)
    result.update(_fields(obj, "chineseName", "state", "weights", "publishVersion", "publishTime", "publisher", "freeze"))
    intro = _text(_get(obj, "introduction"), 1200)
    if intro:
        result["introduction"] = intro
    specific = {
        "game": ("developerId", "orgName", "releaseDate", "haveChinese", "restricted", "typeDesc", "country"),
        "organization": ("country", "birthday"), "character": ("birthday", "gender"),
        "person": ("country", "birthday", "gender"),
    }
    result.update(_fields(obj, *specific[kind]))
    sections = ["extensionName", "moreEntry", "website"]
    cids, pids = {}, {}
    if kind == "game":
        sections += ["characters", "staff", "releases"]
        cids = _object(data.get("cidMapping", data.get("cid_mapping", {})), "cidMapping")
        pids = _object(data.get("pidMapping", data.get("pid_mapping", {})), "pidMapping")
    totals = {}
    start = (page - 1) * _PAGE_SIZE
    for section in sections:
        items = _get(obj, section)
        if items is None:
            items = []
        if not isinstance(items, list):
            raise ValueError(f"{section} must be an array")
        totals[section] = len(items)
        result[section] = [_relation(section, _object(item, section), cids, pids)
                           for item in items[start:start + _PAGE_SIZE]]
    total_pages = max(1, (max(totals.values()) + _PAGE_SIZE - 1) // _PAGE_SIZE)
    if page > total_pages:
        raise ValueError(f"page exceeds {total_pages}")
    result["pagination"] = {"page": page, "pageSize": _PAGE_SIZE, "totalPages": total_pages,
                            "hasNext": page < total_pages, "totals": totals}
    return result


def rows(kind: str, items: list) -> list[dict]:
    """Project an already-paged game or topic list without silently dropping rows."""
    if kind not in ("game", "topic") or not isinstance(items, list) or len(items) > _MAX_ROWS:
        raise ValueError("expected a game or topic page of at most 20 rows")
    output = []
    for item in items:
        obj = _object(item, "row")
        if kind == "game":
            record = _base(obj, kind, "gid", "id")
            record.update(_fields(obj, "chineseName", "orgName", "releaseDate", "restricted", "haveChinese", "state", "score"))
            org = _id(_get(obj, "orgId", "developerId"))
            if org is not None:
                record["orgId"] = org
        else:
            record = _base(obj, kind, "topicId", "id")
            record.update(_fields(obj, "author", "createAt", "topicCategory", "publishTime", "views", "replyNum", "likesNum", "favoritesNum"))
            intro = _text(_get(obj, "introduction"), 300)
            if intro:
                record["introduction"] = intro
        output.append(record)
    return output
