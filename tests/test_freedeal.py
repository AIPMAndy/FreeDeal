"""FreeDeal 离线测试：只用 tests/fixtures 里的本地样本，不联网。"""
import json
import sys
import tempfile
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import freedeal_core as core  # noqa: E402
import collect  # noqa: E402
import build  # noqa: E402

XIANBAO = {"id": "xianbao", "name": "线报酷", "home": "https://new.xianbao.fun/"}
RULES = json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8"))
SOURCES = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
REQUIRED = ["id", "title", "url", "source", "source_url", "category", "price", "published_at",
            "first_seen_at", "checked_at", "excerpt"]


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


class ParseTests(unittest.TestCase):
    def test_xianbao_json(self):
        deals = core.parse_xianbao_json(fixture("xianbao_feed.json"), XIANBAO, "全站")
        self.assertEqual(len(deals), 20)
        d = deals[0]
        self.assertTrue(d["id"].startswith("xianbao:"))
        self.assertTrue(d["url"].startswith("https://new.xianbao.fun/"))
        self.assertEqual(d["source"], "线报酷")
        self.assertRegex(d["published_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_xianbao_rss(self):
        deals = core.parse_rss(fixture("xianbao_rss.xml"), XIANBAO, "全站 RSS")
        self.assertEqual(len(deals), 50)
        self.assertTrue(all(d["url"].startswith("https://new.xianbao.fun/") for d in deals))

    def test_excerpt_is_short_and_not_full_article(self):
        deals = core.parse_xianbao_json(fixture("xianbao_feed_iqnew.json"), XIANBAO, "爱Q生活网")
        for d in deals:
            self.assertLessEqual(len(d["excerpt"]), core.EXCERPT_LIMIT + 1)
        long_content = "内容" * 500
        self.assertLessEqual(len(core.make_excerpt(long_content, "标题")), core.EXCERPT_LIMIT + 1)

    def test_optional_parsers(self):
        v2 = core.parse_atom(fixture("v2ex_free.xml"), {"id": "v2ex_free", "name": "V2EX", "home": "https://www.v2ex.com/go/free"})
        self.assertEqual(len(v2), 50)
        self.assertNotIn("#reply", v2[0]["url"])
        tg = core.parse_telegram_preview(fixture("telegram_preview.html"), {"id": "telegram_baipiaotg", "name": "TG", "home": "https://t.me/s/baipiaotg"})
        self.assertGreater(len(tg), 0)
        self.assertTrue(all(d["url"].startswith("https://t.me/baipiaotg/") for d in tg))
        ym = core.parse_yangmao_json(fixture("yangmao_deals.json"), {"id": "yangmao_radar", "name": "羊毛雷达", "home": "https://icb.qd.je/"})
        self.assertEqual(len(ym), 5)

    def test_gate_page_detected(self):
        self.assertTrue(core.looks_like_gate(fixture("xianbao_gate.html")))
        self.assertFalse(core.looks_like_gate(fixture("xianbao_feed.json")))

    def test_price_extraction(self):
        self.assertEqual(core.extract_price(9.9, ""), 9.9)
        self.assertEqual(core.extract_price(None, "妙管家洁厕泡泡 9.9元"), 9.9)
        self.assertEqual(core.extract_price(None, "建行5元"), 5.0)
        self.assertIsNone(core.extract_price(None, "支付宝1.58"))


class ClassifyTests(unittest.TestCase):
    def cat(self, title, excerpt=""):
        return core.classify({"title": title, "excerpt": excerpt}, RULES)

    def test_categories_present(self):
        names = [c["name"] for c in RULES["categories"]] + [RULES["fallback"]]
        self.assertEqual(names, ["AI 免费额度", "云 / VPS", "话费流量", "银行支付", "外卖出行", "会员影音", "免费实物", "其他"])

    def test_each_category(self):
        self.assertEqual(self.cat("工行升金礼上礼 反馈20元微信立减金"), "银行支付")
        self.assertEqual(self.cat("移动无门槛0.39元话费7张"), "话费流量")
        self.assertEqual(self.cat("美团免费领 6元免费升杯券+排队加速卡"), "外卖出行")
        self.assertEqual(self.cat("QQ音乐登录王者荣耀 抽7-365天豪华绿钻"), "会员影音")
        self.assertEqual(self.cat("海伦斯免费领干杯节畅饮券 亲测已领秒到"), "免费实物")
        self.assertEqual(self.cat("免费 Gemini 20x"), "AI 免费额度")
        self.assertEqual(self.cat("每月免费拿域名福利来了"), "云 / VPS")
        self.assertEqual(self.cat("老街口蒜香花生400g×3袋 20.1元"), "其他")

    def test_no_false_positives(self):
        self.assertEqual(self.cat("库博光学隐形眼镜日抛10片装 20元"), "其他")
        self.assertEqual(self.cat("inne因你维生素C儿童补剂", "领券88vip双12消费券"), "其他")
        self.assertEqual(self.cat("黛珂植物欣韵水乳 438元", "水乳需加入店铺会员"), "其他")
        self.assertEqual(self.cat("南方航空里程兑E卡 亲测10元京东E卡秒到", "E卡是直接充值秒到的哦"), "其他")

    def test_short_title_uses_excerpt(self):
        self.assertEqual(self.cat("瑞幸", "#小程序://瑞幸咖啡/abc"), "外卖出行")


class DedupeTests(unittest.TestCase):
    def test_same_item_from_json_and_rss_is_merged(self):
        a = core.parse_xianbao_json(fixture("xianbao_feed.json"), XIANBAO, "全站")
        b = core.parse_rss(fixture("xianbao_rss.xml"), XIANBAO, "全站 RSS")
        merged = core.dedupe(a + b)
        ids = [d["id"] for d in merged]
        self.assertEqual(len(ids), len(set(ids)))
        urls = [core.canonical_url(d["url"]) for d in merged]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertLess(len(merged), len(a) + len(b))
        self.assertGreaterEqual(len(merged), max(len(a), len(b)))

    def test_tracking_params_and_fragments_do_not_split(self):
        base = {"source": "线报酷", "source_id": "xianbao", "source_url": "", "channel": None, "price": None,
                "published_at": "2026-12-15T00:00:00Z", "excerpt": ""}
        deals = [
            dict(base, id="a:1", title="建行 5 元立减金", url="https://example.com/x/1.html?utm_source=rss"),
            dict(base, id="a:2", title="另一条不同标题的线报", url="https://example.com/x/1.html"),
            dict(base, id="a:3", title="建行5元立减金", url="https://example.com/x/3.html"),
        ]
        merged = core.dedupe(deals)
        self.assertEqual(len(merged), 1)


class FakeFetcher:
    def __init__(self, mapping):
        self.mapping = mapping
        self.requests = 0

    def __call__(self, url):
        self.requests += 1
        value = self.mapping.get(url)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise urllib.error.URLError("offline test: no fixture for " + url)
        return value


def fixture_mapping():
    mapping = {}
    for source in SOURCES["sources"]:
        for ep in source["endpoints"]:
            mapping[ep["url"]] = None
    mapping["https://new.xianbao.fun/api/v1/feed?page=1&limit=50"] = fixture("xianbao_feed.json")
    mapping["https://new.xianbao.fun/api/v1/feed?cate=iqnew&limit=50"] = fixture("xianbao_feed_iqnew.json")
    mapping["https://new.xianbao.fun/api/v1/feed?cate=zuankeba&limit=50"] = fixture("xianbao_feed.json")
    mapping["https://new.xianbao.fun/rss.php?limit=50"] = fixture("xianbao_rss.xml")
    return mapping


class PipelineTests(unittest.TestCase):
    def test_optional_sources_default_off(self):
        enabled = {s["id"]: s["enabled"] for s in SOURCES["sources"]}
        self.assertTrue(enabled["xianbao"])
        for sid in ("v2ex_free", "telegram_baipiaotg", "yangmao_radar"):
            self.assertFalse(enabled[sid])
        ids = set(enabled)
        self.assertFalse(ids & {"promo_magpie", "buywhere", "linux_do"})

    def test_first_and_second_run_marks_new(self):
        fetcher = FakeFetcher(fixture_mapping())
        data1, status1, failed1 = collect.run(SOURCES, RULES, {}, {}, fetcher, "2026-12-15T10:00:00Z")
        self.assertFalse(failed1)
        self.assertFalse(data1["hasPreviousSnapshot"])
        self.assertEqual(data1["newIds"], [])
        for d in data1["deals"]:
            for key in REQUIRED:
                self.assertIn(key, d)
        self.assertEqual(fetcher.requests, 4)  # 只请求启用的线报酷 4 个接口

        mapping = fixture_mapping()
        extra = json.loads(mapping["https://new.xianbao.fun/api/v1/feed?cate=iqnew&limit=50"])
        item = dict(extra["data"]["items"][0])
        item.update(id=99999901, title="测试新增：建行 10 元立减金", url="https://new.xianbao.fun/iqnew/99999901.html")
        extra["data"]["items"].insert(0, item)
        mapping["https://new.xianbao.fun/api/v1/feed?cate=iqnew&limit=50"] = json.dumps(extra, ensure_ascii=False)
        data2, status2, _ = collect.run(SOURCES, RULES, data1, status1, FakeFetcher(mapping), "2026-12-15T12:00:00Z")
        self.assertTrue(data2["hasPreviousSnapshot"])
        self.assertEqual(data2["newIds"], ["xianbao:99999901"])
        old = next(d for d in data2["deals"] if d["id"] == data1["deals"][0]["id"])
        self.assertEqual(old["first_seen_at"], "2026-12-15T10:00:00Z")
        self.assertEqual(old["checked_at"], "2026-12-15T12:00:00Z")

    def test_source_failure_keeps_previous_data(self):
        data1, status1, _ = collect.run(SOURCES, RULES, {}, {}, FakeFetcher(fixture_mapping()), "2026-12-15T10:00:00Z")
        broken = {url: urllib.error.URLError("network down") for url in fixture_mapping()}
        data2, status2, failed = collect.run(SOURCES, RULES, data1, status1, FakeFetcher(broken), "2026-12-15T12:00:00Z")
        self.assertTrue(failed)
        self.assertEqual({d["id"] for d in data2["deals"]}, {d["id"] for d in data1["deals"]})
        self.assertEqual(data2["count"], data1["count"])
        src = next(s for s in status2["sources"] if s["id"] == "xianbao")
        self.assertEqual(src["status"], "unavailable")
        self.assertEqual(src["lastSuccessAt"], "2026-12-15T10:00:00Z")
        self.assertTrue(src["errors"])
        # 失败时旧数据的 checked_at 不更新，页面上能看出是上次的结果
        self.assertTrue(all(d["checked_at"] == "2026-12-15T10:00:00Z" for d in data2["deals"]))

    def test_partial_failure_is_marked_partial(self):
        mapping = fixture_mapping()
        mapping["https://new.xianbao.fun/rss.php?limit=50"] = urllib.error.URLError("timeout")
        _, status, failed = collect.run(SOURCES, RULES, {}, {}, FakeFetcher(mapping), "2026-12-15T10:00:00Z")
        self.assertFalse(failed)
        src = next(s for s in status["sources"] if s["id"] == "xianbao")
        self.assertEqual(src["status"], "partial")

    def test_gate_page_counts_as_failure(self):
        mapping = {url: fixture("xianbao_gate.html") for url in fixture_mapping()}
        _, status, failed = collect.run(SOURCES, RULES, {}, {}, FakeFetcher(mapping), "2026-12-15T10:00:00Z")
        self.assertTrue(failed)
        src = next(s for s in status["sources"] if s["id"] == "xianbao")
        self.assertIn("未尝试绕过", " ".join(src["errors"]))


class BuildTests(unittest.TestCase):
    def test_rss_output_is_well_formed(self):
        data, _, _ = collect.run(SOURCES, RULES, {}, {}, FakeFetcher(fixture_mapping()), "2026-12-15T10:00:00Z")
        xml = build.build_rss(data)
        root = ET.fromstring(xml)
        items = root.findall("./channel/item")
        self.assertEqual(len(items), min(build.RSS_LIMIT, data["count"]))
        self.assertTrue(items[0].findtext("link").startswith("https://"))

    def test_dist_contains_expected_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data, status, _ = collect.run(SOURCES, RULES, {}, {}, FakeFetcher(fixture_mapping()), "2026-12-15T10:00:00Z")
            (tmp / "data").mkdir()
            (tmp / "data" / "deals.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            (tmp / "data" / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
            old_root, old_target = build.ROOT, build.TARGET
            try:
                build.ROOT, build.TARGET = ROOT, tmp / "dist"
                build.build()
            finally:
                build.ROOT, build.TARGET = old_root, old_target
            for name in ("index.html", "feed.xml", "data/deals.json", "data/status.json", "assets/app.js", "assets/style.css"):
                self.assertTrue((tmp / "dist" / name).exists(), name)
            footer = _site_footer((tmp / "dist" / "index.html").read_text(encoding="utf-8"))
            self.assertIn("微信 AIPMAndy", footer)
            self.assertIn('href="https://www.a6no1.cn/"', footer)


def _site_footer(html):
    start = html.index('<footer class="foot">')
    return html[start:html.index("</footer>", start)]


class FooterTests(unittest.TestCase):
    def test_public_html_footers_include_andy_contacts(self):
        pages = sorted(p for p in ROOT.glob("*.html"))
        self.assertEqual([p.name for p in pages], ["index.html"])
        for page in pages:
            html = page.read_text(encoding="utf-8")
            if "<footer" not in html:
                continue
            footer = _site_footer(html)
            self.assertIn("微信 AIPMAndy", footer)
            self.assertNotRegex(footer, r"<a\b[^>]*>[^<]*微信")
            self.assertNotRegex(footer, r"<(img|svg|canvas)\b")
            self.assertNotIn("qr", footer.lower())
            self.assertIn('href="https://www.a6no1.cn/"', footer)
            self.assertIn(">公司官网</a>", footer)
            self.assertIn('href="https://metaver.vip/"', footer)
            self.assertIn(">个人官网</a>", footer)


if __name__ == "__main__":
    unittest.main()
