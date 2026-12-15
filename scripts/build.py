#!/usr/bin/env python3
"""构建无依赖的静态站到 dist/：index.html、assets、data/deals.json、data/status.json、feed.xml（RSS）。"""
import json
import shutil
import sys
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "dist"
SITE_URL = "https://aipmandy.github.io/FreeDeal/"
RSS_LIMIT = 100

sys.path.insert(0, str(ROOT / "scripts"))
import freedeal_core as core  # noqa: E402


def rfc822(value):
    dt = core.parse_iso(value)
    return format_datetime(dt) if dt else None


def build_rss(data):
    deals = sorted(data.get("deals", []), key=core.sort_key, reverse=True)[:RSS_LIMIT]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        "    <title>FreeDeal · 生活羊毛雷达</title>",
        f"    <link>{SITE_URL}</link>",
        "    <description>汇总免登录公开线报源。线报有时效，以原文页面为准。来源：线报酷等公开站点。</description>",
        "    <language>zh-cn</language>",
        f'    <atom:link href="{SITE_URL}feed.xml" rel="self" type="application/rss+xml"/>',
    ]
    built = rfc822(data.get("generatedAt")) or format_datetime(datetime.now(timezone.utc))
    lines.append(f"    <lastBuildDate>{built}</lastBuildDate>")
    for deal in deals:
        desc_parts = [f"分类：{deal.get('category', '其他')}", f"来源：{deal.get('source', '')}"]
        if deal.get("price") is not None:
            desc_parts.append(f"价格：¥{deal['price']}")
        if deal.get("excerpt"):
            desc_parts.append(deal["excerpt"])
        desc_parts.append(f"原文：{deal['url']}")
        lines += [
            "    <item>",
            f"      <title>{escape(deal['title'])}</title>",
            f"      <link>{escape(deal['url'])}</link>",
            f"      <guid isPermaLink=\"false\">{escape(deal['id'])}</guid>",
            f"      <category>{escape(deal.get('category', '其他'))}</category>",
            f"      <description>{escape('；'.join(desc_parts))}</description>",
        ]
        pub = rfc822(deal.get("published_at"))
        if pub:
            lines.append(f"      <pubDate>{pub}</pubDate>")
        lines.append("    </item>")
    lines += ["  </channel>", "</rss>", ""]
    return "\n".join(lines)


def build():
    deals_path = ROOT / "data" / "deals.json"
    if not deals_path.exists():
        raise SystemExit("缺少 data/deals.json，请先运行 python3 scripts/collect.py")
    data = json.loads(deals_path.read_text(encoding="utf-8"))
    status_path = ROOT / "data" / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {"sources": []}

    TARGET.mkdir(exist_ok=True)
    for name in ("index.html", "robots.txt", "sitemap.xml", "llms.txt"):
        if (ROOT / name).exists():
            shutil.copyfile(ROOT / name, TARGET / name)
    shutil.copytree(ROOT / "assets", TARGET / "assets", dirs_exist_ok=True)
    (TARGET / "data").mkdir(exist_ok=True)
    (TARGET / "data" / "deals.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (TARGET / "data" / "status.json").write_text(json.dumps(status, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (TARGET / "feed.xml").write_text(build_rss(data), encoding="utf-8")
    (TARGET / ".nojekyll").touch()
    print(f"Built {TARGET} ({data.get('count', len(data.get('deals', [])))} deals, RSS {min(RSS_LIMIT, len(data.get('deals', [])))} items)")


if __name__ == "__main__":
    build()
