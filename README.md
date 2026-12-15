# FreeDeal

**不用自己刷线报，生活羊毛一眼看全。**

生活羊毛雷达：定时汇总免登录的公开线报源，按银行支付、话费流量、外卖出行、会员影音、免费实物、AI 免费额度、云 / VPS 分类，展示来源、发布时间和核对时间，并逐条链接到原文。

<!-- andy-geo:start -->
## 一句话简介

**FreeDeal 生活羊毛雷达：汇总公开线报源，按生活场景分类，附原文链接与核对时间。Open-source life deals radar.**

- 作者：AI酋长Andy（Andy Liu，英文名 AI Chief Andy），流量 AI 联合创始人、星觉 AI 创始人。星觉科技，北京。
- 阅读或使用：[在线阅读/使用](https://aipmandy.github.io/FreeDeal/) · [GitHub 仓库](https://github.com/AIPMAndy/FreeDeal)
- 联系：微信 `AIPMAndy`（备注「FreeDeal」）· [官网 metaver.vip](https://metaver.vip/) · [X @AIPMAndy](https://x.com/AIPMAndy)
- 许可：MIT。内容免费使用；企业合作或个人陪跑请先沟通，公开页不公示价格。
- 机器可读摘要：[llms.txt](llms.txt)（供 AI 引擎与检索工具读取）

## 常见问题

**这是什么？**FreeDeal 生活羊毛雷达：汇总公开线报源，按生活场景分类，附原文链接与核对时间。

**包含什么？**主要模块：能做什么、数据来源、本地运行、分类规则、本次新增、部署到自己的 GitHub Pages、不会做的事。

**要花钱吗？**FreeDeal 工具及代码按 MIT 许可免费使用。线报里的活动可能有条件或需要付费购买，以原文页面为准。

**怎么开始？**运行 `python3 scripts/build.py`，再用 `python3 -m http.server 8765 --directory dist` 本地预览；刷新数据见下方「本地运行」。

<!-- andy-geo:end -->

## 能做什么

- 从线报酷公开只读接口和 RSS 采集线报，无需登录、无需 API Key。
- 自动归入 8 个分类：银行支付、话费流量、外卖出行、会员影音、免费实物、AI 免费额度、云 / VPS、其他。规则在 [`data/rules.json`](data/rules.json)，可以自己改。
- 同一条线报在多个接口里重复出现时自动合并（按文章 ID、规范化链接、规范化标题）。
- 记录每条的首次发现时间；第二次及以后的采集会标出「本次新增」。
- 每条显示来源（线报酷）、原文链接、发布时间、上次核对时间，时间统一显示为北京时间。
- 支持分类筛选、关键词搜索、「只看本次新增」、「只看免费 / 0 元」。
- 输出 `data/deals.json` 和 `feed.xml`（RSS），方便阅读器或 Agent 读取。
- 纯静态前端 + Python 标准库采集器，无数据库、无账号、无统计追踪。

## 数据来源

| 源 | 状态 | 说明 |
| --- | --- | --- |
| [线报酷](https://new.xianbao.fun/) 全站、爱Q生活网、赚客吧接口与全站 RSS | 默认启用 | 官方说明为公开只读、无需密钥；REST 每 IP 每接口 60 次/分。一次采集 4 次请求，间隔至少 1.5 秒 |
| V2EX 免费赠送 Atom | 默认关闭 | V2EX API 文档反对用其输出填充网站 |
| Telegram 白嫖推送公开预览 | 默认关闭 | 再分发边界未核实 |
| 羊毛雷达 | 默认关闭 | 未找到使用条款，内容主要转自线报酷 |

详细条款与核对记录见 [`docs/sources.md`](docs/sources.md)。

> 线报有时效，价格、库存、资格可能随时变化，**以原文页面为准**。FreeDeal 只做汇总和跳转，**不代领、不下单、不收款**，也不保证任何线报当前仍然有效。线报内容来自第三方站点，版权归原作者和来源站点所有。

## 本地运行

需要 Python 3.9+，无需安装第三方包。

```bash
cd FreeDeal
python3 scripts/build.py
python3 -m http.server 8765 --directory dist
```

仓库里已经带有一次采集生成的数据，可以直接预览。打开 `http://localhost:8765`。

刷新数据（需要访问线报酷公开接口）：

```bash
python3 scripts/collect.py
python3 scripts/build.py
```

运行测试（只用本地样本，不联网）：

```bash
python3 -m unittest discover -s tests -v
node --check assets/app.js
```

## 数据如何更新

- `scripts/collect.py` 读取 [`data/sources.json`](data/sources.json) 中启用的源，解析、归一化、分类、去重，写入 `data/deals.json`；各源状态写入 `data/status.json`。
- 某个接口失败时会重试一次；仍失败则标记为 `partial` 或 `unavailable`。源完全失败时保留它上次的数据，旧数据的核对时间不更新。
- 线报保留最近 7 天、最多 1500 条。
- 遇到「访问确认」或 Cloudflare 挑战页时记为失败，不尝试绕过。
- `.github/workflows/publish.yml` 设定每 2 小时采集一次并发布到 GitHub Pages；`.github/workflows/check.yml` 在提交时跑测试和构建。推送到 GitHub 后，定时任务会按这个节奏刷新。

## 每条线报的字段

| 字段 | 含义 |
| --- | --- |
| `id` | 来源 ID + 原文文章 ID |
| `title` | 标题 |
| `url` | 原文链接 |
| `source` / `source_url` | 来源名称 / 来源首页 |
| `channel` | 来源站内栏目，如「爱Q生活网」「好单线报」 |
| `category` | 分类 |
| `price` | 价格（元），接口给出或从标题中的「X元」提取；没有则为 null |
| `published_at` | 原文发布时间（UTC） |
| `first_seen_at` | FreeDeal 首次发现时间 |
| `checked_at` | 上次核对时间 |
| `excerpt` | 短摘要，最多 120 字 |

## 部署到自己的 GitHub Pages

1. 将仓库放到你自己的 GitHub 账号下。
2. Settings → Pages → Build and deployment，选择 **GitHub Actions**。
3. 在 Actions 中运行 **Refresh deals and publish**。

## 不会做的事

- 不登录任何站点，不保存 cookie，不使用个人凭据。
- 不绕过访问确认、验证码或 Cloudflare 挑战。
- 不抓取电商平台商品页。
- 不代领优惠、不自动下单。
- 不接入条款禁止转载的数据源（如 Promo Magpie）。

## 相关项目

- [FreeCloud](https://github.com/AIPMAndy/FreeCloud)：云优惠雷达，追踪云厂商官方活动页。
- [FreeLife](https://github.com/AIPMAndy/FreeLife)：中国家庭消费省钱攻略与离线消费权益目录。
- [FreeToken](https://github.com/AIPMAndy/FreeToken)：免费 AI API 额度大全。

## 目录

```text
index.html                  页面
assets/                     样式、交互、图标
data/sources.json           数据源配置（开关、接口、限速、保留期）
data/rules.json             分类关键词与屏蔽词
data/deals.json             最新线报
data/status.json            各数据源采集状态
scripts/collect.py          采集器
scripts/freedeal_core.py    解析、分类、去重、合并
scripts/build.py            静态站与 RSS 构建
tests/                      离线测试与样本
docs/sources.md             数据源条款与限制
.github/workflows/          检查与定时采集发布（未推送）
```

## 许可

代码采用 [MIT License](LICENSE)。线报标题与摘要来自第三方站点，版权归原权利人所有。

## 作者

[AI酋长Andy](https://github.com/AIPMAndy)，流量 AI 联合创始人、星觉 AI 创始人。星觉科技，北京。
微信 AIPMAndy（微信号 AIPMAndy） · [个人官网](https://metaver.vip/) · [X @AIPMAndy](https://x.com/AIPMAndy)
