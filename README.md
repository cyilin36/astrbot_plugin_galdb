# VNDB 视觉小说查询

面向 AstrBot 的视觉小说资料查询插件。通过 [VNDB Kana API](https://api.vndb.org/kana) 查询游戏、角色、声优、制作人员、厂商和发行版本，无需账号、Token 或 API 密钥。

## 安装与迁移

1. 在 AstrBot 管理面板从本地 ZIP 安装，或将插件置于 `data/plugins/astrbot_plugin_vndb/` 并重新加载。
2. 配置支持工具调用的聊天模型，在当前人格中启用 `galdb_lookup` 和 `galdb_browse`。
3. 从旧版「月幕 Galgame 档案查询」迁移时，先停用旧插件 `astrbot_plugin_galdb`。新插件不读取旧凭据，月幕数字 ID 不能用于 VNDB。旧工具 `ymgal_lookup` 和 `ymgal_browse` 不再提供。

## 查询

| 工具 | 模式 | 用途 |
| --- | --- | --- |
| `galdb_lookup` | `game`、`character`、`person`、`organization`、`release` | 按名称检索候选，或用对应的 `v`、`c`、`s`、`p`、`r` 前缀 ID 获取档案。中文名可用性取决于 VNDB 是否收录。 |
| `galdb_browse` | `organization`、`releases` | 按开发商 ID 列出作品，或按日期区间列出发行版本。日历以版本为单位，同一游戏可能出现多次。 |
| `galdb_browse` | `rating`、`random` | 按 VNDB 评分浏览游戏，或近似随机选取 1 至 10 部作品。随机结果不是均匀抽样。 |
| `galdb_browse` | `characters`、`versions` | 按游戏 ID 查询角色表（包括未配音角色）或各语言、平台的发行版本。 |

对话示例：

- “查《命运石之门》的本篇，告诉我红莉栖的声优。”
- “发《Ever17》（`v17`）的游戏截图，再看下一页。”
- “列出 KID（`p8`）开发的作品。”
- “查 2025 年 4 月发售的版本，标出平台和语言。”

## 图片

默认启用图片，不按性内容、暴力标记或评级票数筛选；未评级图片也可发送。用户要求图片时，插件可发送游戏封面、角色主图或游戏截图。名称搜索仅返回候选，确认条目后按 ID 发图。截图每页最多三张，可翻页查看其余截图。图片消息不附加条目链接；普通查询结果保留来源链接。

管理员可关闭 `allow_images`，禁用图片消息并从工具结果中移除图片地址。插件不提供以图搜游戏、完整 CG 图集或月幕资讯与专栏。

## 使用条款

查询仅将所需关键词、ID、筛选和分页参数提交至 VNDB，不发送聊天全文或会话标识。插件按字段请求数据，短时缓存常规查询。VNDB API 免费用于非商业用途；对外提供服务时请遵守 [API 使用条款](https://api.vndb.org/kana#usage-terms) 和[数据许可](https://vndb.org/d17#4)。封面及截图的版权不因 API 提供访问而转让。
