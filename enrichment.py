"""Conservatively identify the same VNDB entry and project missing information."""

import re
import unicodedata
from copy import deepcopy

from .views import PREFIXES, safe_image


_MODES = {"game", "character", "person", "organization"}
_VN_LINK = re.compile(r"https://(?:www\.)?vndb\.org/([vcsp][1-9][0-9]{0,9})/?", re.I | re.ASCII)
_FIELDS = {
    "game": ("released", "chineseName", "rating", "votecount", "average", "devstatus", "length",
             "length_minutes", "length_votes", "languages", "platforms", "olang", "developers", "relations",
             "tags", "staff", "va", "screenshots"),
    "character": ("birthday", "age", "height", "weight", "blood_type", "gender", "traits", "vns"),
    "person": ("lang", "gender"), "organization": ("lang", "type"),
}
_OVERLAP = {"description": ("introduction",), "released": ("releaseDate",), "aliases": ("extensionName",),
            "developers": ("orgName",)}


def _present(value):
    return value is not None and value != "" and value != [] and value != {}


def _name(value):
    if not isinstance(value, str) or len(value) > 200 or value.rstrip().endswith(("…", "...")):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _names(record, *, aliases=False):
    values = [record.get(key) for key in ("name", "chineseName", "alttitle", "original")]
    if aliases:
        for key in ("extensionName", "aliases"):
            for item in record.get(key, []):
                if isinstance(item, dict):
                    values.extend((item.get("name"), item.get("latin")))
                else:
                    values.append(item)
    return {name for value in values if (name := _name(value))}


def _dates(mode, primary, other):
    """Return (contradiction, corroboration) without treating partial dates as full dates."""
    if mode == "game":
        left, right = primary.get("releaseDate"), other.get("released")
        if all(isinstance(v, str) and re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}){0,2}", v) for v in (left, right)):
            length = min(len(left), len(right))
            return left[:length] != right[:length], left == right and length == 10
    if mode == "character":
        left, right = primary.get("birthday"), other.get("birthday")
        if isinstance(left, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", left):
            if isinstance(right, list) and len(right) == 2 and all(type(n) is int and n > 0 for n in right):
                same = list(map(int, left[5:].split("-"))) == right
                return not same, same
    return False, False


def _linked_ids(primary, prefix):
    ids = set()
    for site in primary.get("website", []):
        link = site.get("link") if isinstance(site, dict) else None
        match = _VN_LINK.fullmatch(link) if isinstance(link, str) else None
        if match and match[1].lower().startswith(prefix):
            ids.add(match[1].lower())
    return ids


async def _candidate(catalog, mode, primary):
    # A title that Catalog.lookup would interpret as a typed ID cannot be searched safely here.
    term = next((v for v in (primary.get("name"), primary.get("chineseName")) if _name(v)
                 and len(v.strip()) <= 120 and not re.fullmatch(r"[vcpsr][0-9]+", v.strip(), re.I)), None)
    if not term:
        return None
    data = await catalog.lookup(mode, term.strip(), 1)
    if (not isinstance(data, dict) or data.get("hasNext") is not False or data.get("page", 1) != 1
            or not isinstance(data.get("items"), list) or data.get("total", len(data["items"])) != len(data["items"])):
        return None
    names = _names(primary)
    matches = set()
    for item in data["items"]:
        if not isinstance(item, dict):
            return None
        if not names.intersection(_names(item)):
            continue
        identifier = item.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(PREFIXES[mode] + r"[1-9][0-9]{0,9}", identifier):
            return None
        if _dates(mode, primary, item)[0]:
            return None
        matches.add(identifier)
    return matches.pop() if len(matches) == 1 else None


def _missing(mode, primary, detail):
    fields = {}
    for key in ("description", "aliases", "mainImg", *_FIELDS[mode]):
        if any(_present(primary.get(name)) for name in (key, *_OVERLAP.get(key, ()))):
            continue
        if key == "va" and primary.get("characters") and all(
                role.get("cvName") and role.get("cvId") not in (None, "", "0", 0)
                for role in primary["characters"]):
            # A cast list alone does not mean YMGal supplied the voice credits.
            continue
        value = detail.get(key)
        if key == "chineseName" and _name(value) == _name(detail.get("name")):
            # VNDB's projection falls back to the regular display name when no translation exists.
            continue
        if key == "mainImg":
            value = safe_image(value)
        if key == "screenshots":
            value = [url for url in value if safe_image(url)][:3] if isinstance(value, list) else None
        if _present(value):
            fields[key] = deepcopy(value)
    return fields


async def supplement(catalog, mode, primary, page=1):
    """Return an attributed addendum or None. At most one search and one detail lookup."""
    mode = "game" if mode == "exact" else mode
    if (mode not in _MODES or page != 1 or not isinstance(primary, dict) or "items" in primary
            or not isinstance(primary.get("id"), str) or not re.fullmatch(r"[0-9]{1,19}", primary["id"])):
        return None
    linked = _linked_ids(primary, PREFIXES[mode])
    if len(linked) > 1:
        return None
    identifier = next(iter(linked)) if linked else await _candidate(catalog, mode, primary)
    if not identifier:
        return None
    detail = await catalog.lookup(mode, identifier, 1)
    if not isinstance(detail, dict) or detail.get("id") != identifier or "items" in detail:
        return None
    conflict, corroborated = _dates(mode, primary, detail)
    if conflict:
        return None
    if not linked:
        if not _names(primary).intersection(_names(detail)):
            return None
        if mode != "game" and not corroborated and len(_names(primary, aliases=True) & _names(detail, aliases=True)) < 2:
            return None
    fields = _missing(mode, primary, detail)
    return {"source": "VNDB", "id": identifier, "url": f"https://vndb.org/{identifier}", "fields": fields} if fields else None
