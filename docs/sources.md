# 数据源说明

核对日期：2026-12-15（北京时间）。配置文件：[data/sources.json](../data/sources.json)。

## 默认启用

| 源 | 接口 | 登录 / Key | 限制与规范 |
| --- | --- | --- | --- |
| 线报酷 · 全站 | https://new.xianbao.fun/api/v1/feed?page=1&limit=50 | 不需要 | 官方 llms.txt / OpenAPI 写明公开只读、无需密钥；REST 每 IP 每接口 60 次/分 |
| 线报酷 · 爱Q生活网 | https://new.xianbao.fun/api/v1/feed?cate=iqnew&limit=50 | 不需要 | 同上 |
| 线报酷 · 赚客吧 | https://new.xianbao.fun/api/v1/feed?cate=zuankeba&limit=50 | 不需要 | 同上 |
| 线报酷 · 全站 RSS | https://new.xianbao.fun/rss.php?limit=50 | 不需要 | 带 ETag，支持条件请求 |

实测：feed 接口每次最多返回 20 条（即使传 limit=50），RSS 返回 50 条。一次采集共 4 次请求，请求间隔至少 1.5 秒，远低于 60 次/分。

线报酷 llms.txt 引用规范：注明来源与发布时间；逐条附上链接。FreeDeal 每条都显示「来源：线报酷」、发布时间，并链接到线报酷原文页。只保存标题、短摘要（最多 120 字）、价格和时间，不保存全文。

线报酷的 HTML 页面（如 /agent.html）对脚本会返回「访问确认」页。采集器如果收到这种页面，会把该接口记为失败，不尝试绕过。

## 可选，默认关闭

| 源 | 接口 | 默认关闭的原因 |
| --- | --- | --- |
| V2EX 免费赠送 | https://www.v2ex.com/feed/free.xml | V2EX API 文档写明反对用其输出填充网站；建议只在本地自用时开启 |
| Telegram 白嫖推送 | https://t.me/s/baipiaotg | 公开网页预览可以免登录读取，但再分发边界未核实；开启后只保存标题和链接 |
| 羊毛雷达 | https://icb.qd.je/api.php?action=deals&limit=50 | 未找到使用条款，且内容主要转自线报酷，重复度高 |

开启方法：把 data/sources.json 中对应源的 enabled 改为 true，再运行 python3 scripts/collect.py。

## 不接入

- Promo Magpie：feed 使用条款禁止用来填充其他优惠站。
- BuyWhere：高额度需要注册领取 API Key；条款禁止批量复制底层数据。
- LINUX DO：对脚本返回 Cloudflare 挑战页（403），不绕过。
- 任何需要登录、cookie 或个人凭据的接口（例如线报酷个人版 MCP）。
- 电商平台商品页抓价。
