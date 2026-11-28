"""Bounded, read-only projections of VNDB Kana responses."""

import re
from urllib.parse import urlsplit


PREFIXES = {"game": "v", "organization": "p", "person": "s", "character": "c", "release": "r"}
_SCREEN_PAGE = 3
_RELATION_PAGE = 5
_SPOILER = re.compile(r"\[(/?)spoiler(?:=[^\]]*)?\]", re.I)


def safe_image(url: object) -> str | None:
    """Accept only absolute, credential-free URLs on VNDB's official image CDN."""
    if not isinstance(url, str) or len(url) > 512 or "\\" in url:
        return None
    if any(ch.isspace() or not ch.isprintable() for ch in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if (parts.scheme == "https" and parts.netloc.lower() in {"t.vndb.org", "t.vndb.org:443"}
            and parts.path.strip("/")):
        return url
    return None


def _text(value, limit=160):
    if not isinstance(value, str):
        raise ValueError("invalid text field")
    # Hide nested spoilers; a missing closing tag hides the rest of the string.
    if "[spoiler" in value.lower():
        chunks, depth, pos = [], 0, 0
        for match in _SPOILER.finditer(value):
            if not depth:
                chunks.append(value[pos:match.start()])
            if match[1]:
                depth = max(0, depth - 1)
            else:
                depth += 1
            pos = match.end()
        if not depth:
            chunks.append(value[pos:])
        value = "".join(chunks)
    value = value.strip()
    return value[:limit - 1] + "…" if len(value) > limit else value


def _object(obj):
    if not isinstance(obj, dict):
        raise ValueError("expected a VNDB record")
    return obj


def _array(obj, key):
    value = obj.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"expected a list in {key}")
    return value


def _scalars(obj, keys, limit=120):
    record = {}
    for key in keys.split():
        value = _object(obj).get(key)
        if value is None:
            continue
        if isinstance(value, str):
            value = _text(value, limit)
        elif type(value) not in (int, float, bool):
            raise ValueError(f"expected a scalar in {key}")
        record[key] = value
    return record


def _image(value):
    return safe_image(value.get("url")) if isinstance(value, dict) else None


_SUMMARY = {
    "game": "alttitle released olang rating votecount", "release": "alttitle released minage",
    "organization": "original lang type", "person": "original lang gender ismain", "character": "original",
}
_DETAILS = {
    "game": "devstatus length length_minutes length_votes average", "release": "patch official freeware has_ero voiced engine",
    "person": "", "organization": "", "character": "age blood_type height weight",
}
# Field lists also serve as output allowlists for nested records. No source objects escape.
_GROUPS = {
    "game": {"titles": "lang title latin official main", "aliases": None, "developers": "id name original",
             "tags": "id name rating", "relations": "id title relation relation_official",
             "staff": "id name original role", "va": "voice"},
    "release": {"languages": "lang title mtl main", "producers": "id name developer publisher",
                "vns": "id title rtype", "media": "medium qty"},
    "character": {"aliases": None, "traits": "id group_name name", "vns": "id title role"},
    "person": {"aliases": "name latin ismain"}, "organization": {"aliases": None},
}


def summary(kind, obj, *, images=False):
    key = "title" if kind in ("game", "release") else "name"
    identifier = _object(obj).get("id")
    if not isinstance(identifier, str) or not re.fullmatch(PREFIXES[kind] + r"[1-9][0-9]{0,9}", identifier):
        raise ValueError("invalid VNDB identifier")
    name = _text(obj.get(key))
    if not name:
        raise ValueError("missing VNDB name")
    record = {"id": identifier, "name": name, "url": f"https://vndb.org/{identifier}"}
    record.update(_scalars(obj, _SUMMARY[kind]))
    if kind in ("game", "release"):
        record["platforms"] = [_text(item, 24) for item in _array(obj, "platforms")[:20]]
    if kind == "game":
        record["languages"] = [_text(item, 12) for item in _array(obj, "languages")[:40]]
        localized = {item["lang"]: _text(item["title"]) for item in _array(obj, "titles")
                     if _object(item).get("lang") in ("zh-Hans", "zh-Hant", "zh") and item.get("title")}
        record["chineseName"] = next((localized[lang] for lang in ("zh-Hans", "zh-Hant", "zh") if localized.get(lang)), name)
    if kind == "release":
        record["languages"] = [_text(_object(item)["lang"], 12) for item in _array(obj, "languages")[:40]
                               if _object(item).get("lang")]
    if images:
        cover = _image(obj.get("image"))
        if kind == "release":
            cover = next((url for item in _array(obj, "images") if _object(item).get("type") in {"pkgfront", "dig"}
                          and (url := _image(item))), None)
        record["mainImg"] = cover
    return record


def _nonspoiler(obj):
    level = _object(obj).get("spoiler")
    return type(level) is int and level == 0 and not obj.get("lie")


def cast_roles(obj, game_id):
    """Only reveal this character's confirmed, non-spoiler roles in this VN."""
    return sorted({_text(item["role"], 20) for item in _array(obj, "vns")
                   if _nonspoiler(item) and item.get("id") == game_id and item.get("role")})


def detail(kind, obj, page):
    result = summary(kind, obj, images=True)
    result.update(_scalars(obj, _DETAILS[kind]))
    for field in ("notes", "description"):
        if obj.get(field):
            result[field] = _text(obj[field], 1200)
    if kind == "character":
        for field in ("sex", "gender"):
            values = obj.get(field) or []
            if isinstance(values, list) and values and isinstance(values[0], str):
                result[field] = _text(values[0], 16)  # Index 1 contains the spoiler identity.
        if obj.get("birthday") is not None:
            birthday = _array(obj, "birthday")
            if len(birthday) == 2 and all(type(n) is int for n in birthday):
                result["birthday"] = birthday[:]
    totals = {}
    pages = 1
    for group, fields in _GROUPS[kind].items():
        values = _array(obj, group)
        if group in ("tags", "traits") or (kind, group) == ("character", "vns"):
            values = [item for item in values if _nonspoiler(item)]
        totals[group] = len(values)
        pages = max(pages, (len(values) + _RELATION_PAGE - 1) // _RELATION_PAGE)
        start = (page - 1) * _RELATION_PAGE
        selection = values[start:start + _RELATION_PAGE]
        if fields == "voice":
            result[group] = [{key: _scalars(_object(item).get(key), "id name original")
                              for key in ("character", "staff")} for item in selection]
        elif fields is None:
            result[group] = [_text(item) for item in selection]
        else:
            result[group] = [_scalars(item, fields) for item in selection]
    if kind == "game":
        shots = [url for entry in _array(obj, "screenshots") if (url := _image(entry))]
        totals["screenshots"] = len(shots)
        pages = max(pages, (len(shots) + _SCREEN_PAGE - 1) // _SCREEN_PAGE)
        start = (page - 1) * _SCREEN_PAGE
        result["screenshots"] = shots[start:start + _SCREEN_PAGE]
    if page > pages:
        raise ValueError("detail page out of range")
    result["pagination"] = {"page": page, "totalPages": pages, "hasNext": page < pages,
                            "relationPageSize": _RELATION_PAGE, "screenshotPageSize": _SCREEN_PAGE, "totals": totals}
    return result
