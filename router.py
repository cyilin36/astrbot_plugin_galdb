"""Plan read-only queries without contacting either data source."""

import re

from .catalog import QueryError, _dates, _LANGUAGES
from .views import PREFIXES
from .ymgal.catalog import QueryError as YmgalQueryError, archive_id, date_range


_YM = 'ymgal'
_VN = 'vndb'
_LABEL = {_YM: '月幕', _VN: 'VNDB'}


class RouteError(QueryError):
    def __init__(self, message, source=None):
        super().__init__(message)
        self.source = source


def _lookup_routes(source, mode, value, image, both):
    aliases = mode in ('search', 'exact')
    kind = 'game' if aliases else mode
    pinned = None if source == 'auto' else source
    if kind not in PREFIXES:
        raise RouteError('不支持的档案查询类型。', pinned)
    if aliases and source == _VN:
        raise RouteError('VNDB 名称查询请使用 game。', _VN)
    # Typed IDs must retain their namespace, even for search aliases or errors.
    if re.fullmatch(r'[vpcsr][0-9]+', value.lower()):
        if not re.fullmatch(PREFIXES[kind] + r'[1-9][0-9]{0,9}', value.lower()):
            raise RouteError(f'该类型需要 {PREFIXES[kind]} 开头的有效 VNDB ID。', pinned or _VN)
        return [(_VN, kind)]
    if (not aliases and kind != 'release' and source != _VN
            and re.fullmatch(r'[0-9]+', value)):
        if kind == 'game' and image == 'screenshots' and not (source == 'auto' and both):
            raise RouteError('月幕不提供截图；自动模式下须启用 VNDB 以补充已确认游戏。', _YM)
        return [(_YM, kind)]
    if kind != 'game' or image == 'screenshots':
        return [(_VN, kind)]
    return [(_YM, mode if aliases else 'search'), (_VN, kind)]


def _browse_routes(mode, value, pinned):
    if mode in ('news', 'column'):
        return [(_YM, mode)]
    if mode in ('rating', 'characters', 'versions'):
        return [(_VN, mode)]
    if mode == 'organization':
        if re.fullmatch(r'[0-9]+', value):
            return [(_YM, mode)]
        return [(_VN, mode)]
    if mode in ('releases', 'random'):
        return [(_YM, mode), (_VN, mode)]
    raise RouteError('不支持的浏览类型。', pinned)


def _validate(backend, mode, value, page, lookup):
    max_page = 1000 if backend == _VN else 2**31 - 1
    if type(page) is not int or not 1 <= page <= max_page:
        raise QueryError('页号必须是所选数据源支持的正整数。')
    if not lookup and mode == 'releases':
        (date_range if backend == _YM else _dates)(value)
    elif backend == _YM and mode in ('search', 'exact'):
        if len(value) > 95:
            raise QueryError('月幕查询名称不能超过 95 个字符。')
    elif backend == _YM and (lookup or mode == 'organization'):
        archive_id(value)
    elif not lookup and mode in ('organization', 'versions', 'characters'):
        prefix = 'p' if mode == 'organization' else 'v'
        if not re.fullmatch(prefix + r'[1-9][0-9]{0,9}', value.lower()):
            raise QueryError(f'需要 {prefix} 开头的有效 VNDB ID。')
    elif mode in ('news', 'column') and value:
        raise QueryError('资讯与专栏仅支持翻页；value 请留空。')
    elif mode == 'rating' and value and value not in _LANGUAGES:
        raise QueryError('请输入 VNDB 语言代码，如 ja、en、zh-Hans，或留空。')
    elif mode == 'random' and (page != 1 or (value and not re.fullmatch(r'[1-9]|10', value))):
        raise QueryError('随机游戏数量为 1 至 10，不支持翻页。')


def plan(source, mode, value, page, lookup, image, enable_ymgal, enable_vndb):
    """Return ordered (source, native mode) pairs. RouteError.source may be None."""
    if source not in ('auto', _YM, _VN):
        raise RouteError('source 仅支持 auto、ymgal、vndb。')
    pinned = None if source == 'auto' else source
    enabled = {_YM: enable_ymgal, _VN: enable_vndb}
    if not any(enabled.values()):
        raise RouteError('月幕与 VNDB 数据源均未启用。', pinned)
    if pinned and not enabled[pinned]:
        raise RouteError(f'{_LABEL[pinned]} 数据源未启用。', pinned)
    if not isinstance(mode, str) or not isinstance(value, str):
        raise RouteError('mode 和 value 必须为字符串。', pinned)
    if isinstance(page, float) and page.is_integer():
        page = int(page)
    value = value.strip()
    routes = (_lookup_routes(source, mode, value, image, all(enabled.values())) if lookup else
              _browse_routes(mode, value, pinned))
    if pinned:
        routes = [r for r in routes if r[0] == pinned]
        if not routes:
            raise RouteError(f'{_LABEL[pinned]} 不支持此查询条件。', pinned)
    first = routes[0][0]
    routes = [r for r in routes if enabled[r[0]]]
    if not routes:
        raise RouteError(f'此查询需要启用{_LABEL[first]}数据源。', first)
    first = routes[0][0]
    if image not in ('none', 'cover', 'screenshots'):
        raise RouteError('image 仅支持 none、cover 或 screenshots。', first)
    if image == 'screenshots' and not (lookup and mode in ('game', 'search', 'exact')):
        raise RouteError('截图仅支持游戏档案查询。', first)
    if lookup and (not value or '://' in value or value.startswith('//')):
        raise RouteError('请输入名称或档案 ID，不接受网址。', first)
    if len(value) > 120 or not all(c.isprintable() for c in value):
        raise RouteError('参数不能超过 120 个字符或含控制字符。', first)
    eligible = []
    first_error = None
    for backend, native_mode in routes:
        try:
            _validate(backend, native_mode, value, page, lookup)
        except (QueryError, YmgalQueryError) as exc:
            if first_error is None:
                first_error = RouteError(str(exc), backend)
        else:
            eligible.append((backend, native_mode))
    if not eligible:
        raise first_error
    return eligible if page == 1 else eligible[:1]
