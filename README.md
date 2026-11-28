# 视觉小说查询插件

在 AstrBot 对话中查询视觉小说、角色、声优和厂商资料。插件同时支持 [月幕 Galgame](https://www.ymgal.games/developer) 和 [VNDB](https://api.vndb.org/kana)。可直接提问，例如：“用月幕查《近月少女的礼仪》的配音名单”或“用 VNDB 列出《Ever17》的各平台发行版本”。

## 安装与迁移

1. 在 AstrBot 管理面板从本地 ZIP 安装，或将插件放入 `data/plugins/astrbot_plugin_galdb/` 后重新加载。
2. 选用支持工具调用的聊天模型，在当前人格中启用 `galdb_lookup`（搜索与档案）和 `galdb_browse`（浏览与列表）。
3. 从月幕单源版升级时，沿用插件标识 `astrbot_plugin_galdb` 与已有凭据，将原人格中的 `ymgal_lookup`、`ymgal_browse` 替换为上述两个工具。从 VNDB 单源版迁移时，请先停用 `astrbot_plugin_vndb`，避免同名工具重复注册。

## 选择数据源

两个工具均支持 `source` 参数。默认 `auto` 一次选择一个数据源，不合并两站结果。也可指定 `ymgal` 或 `vndb`；对话中直接说明“用月幕查”或“用 VNDB 查”即可。

| `auto` 下的请求 | 来源 |
| --- | --- |
| 按普通名称查询游戏、角色、人员或厂商；按 `v17`、`c1`、`s1`、`p8`、`r1` 等带前缀的 ID 查询 | VNDB |
| 按纯数字 ID 查询游戏、角色、人员、厂商，或用数字厂商 ID 浏览作品 | 月幕 |
| 游戏名搜索 `search`、近似精确匹配 `exact`、资讯 `news`、专栏 `column` | 月幕 |
| 未指定来源的日期查询 `releases`、随机推荐 `random` | VNDB；可指定月幕 |

两站 ID 不通用。检索到同名候选时，请先确认名称、来源和 ID，再查详情或图片。标题本身是纯数字时，可明确要求按名称搜索，例如“在 VNDB 搜索游戏名 1984”。

## 查询与浏览

| 需求 | 月幕 | VNDB |
| --- | --- | --- |
| 查档案 | `search` 按游戏名或别名找候选；`exact` 按相似度匹配游戏。`game`、`character`、`person`、`organization` 可按月幕数字 ID 查详情。 | `game`、`character`、`person`、`organization`、`release` 可按名称找候选，或按对应前缀 `v`、`c`、`s`、`p`、`r` 的 ID 查详情。 |
| 查厂商作品与发售日 | `organization` 列厂商作品；`releases` 按游戏发售日查询。 | `organization` 列开发商作品；`releases` 按版本发售日查询，可比较平台和语言，同一游戏可出现多次。 |
| 发现作品与阅读 | `random` 随机推荐；`news`、`column` 提供最新资讯与专栏的摘要和原文链接。 | `random` 近似随机推荐，不保证全库等概率；`rating` 按评分浏览，可指定语言，如 `zh-Hans`。 |
| 查单部游戏的角色与版本 | 游戏档案内列出出场角色、配音、制作人员和版本，可翻页。 | 用 `characters` 或 `versions` 加游戏 ID 列出角色或发行版本。 |

页码从 `1` 开始。发售日期范围格式为 `YYYY-MM-DD..YYYY-MM-DD`，含首尾最多 50 天；随机推荐数量为 1 至 10，不支持翻页。

## 图片与配置

默认只回复查询资料；需要图片时，可说“发这部游戏的封面”。月幕可提供档案或文章主图，VNDB 可提供封面、角色图和游戏截图。例如：“发 VNDB `v17` 的第二页截图。”截图每页最多三张。图片来自对应站点的图片服务器，不按性内容、暴力标记或评级票数过滤；未评级图片也可能发送。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `allow_images` | `true` | 设为 `false` 后不发送图片，工具结果也不提供图片地址；仍保留文字资料和条目链接。 |
| `client_id`、`client_secret` | 均为空 | 月幕专属客户端凭据，两项须同时填写；均留空时使用月幕官方公共凭据。VNDB 无需账号或密钥。请勿在对话中发送凭据。 |

## 隐私与使用条款

查询只向选定的数据源发送必要的关键词、ID、筛选及分页参数，不发送聊天全文或会话标识。月幕凭据仅用于月幕认证，不发送给 VNDB。

两个数据源的开放接口均限非商业使用。使用时请注明对应来源，遵守[月幕开发者须知](https://www.ymgal.games/developer)、[VNDB API 使用条款](https://api.vndb.org/kana#usage-terms)及[数据许可](https://vndb.org/d17#4)。图片版权仍属原权利人。
