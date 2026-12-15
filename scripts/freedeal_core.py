"""FreeDeal 核心逻辑：解析、归一化、分类、去重、合并。只用 Python 标准库，不联网。"""
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

UTC = timezone.utc
BEIJING = timezone(timedelta(hours=8))
EXCERPT_LIMIT = 120

TRACKING_PARAMS = re.compile(r"^(utm_|spm|from|ref$|referrer$)", re.I)


# ---------------------------------------------------------------- text helpers
class _Stripper(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip += 1
        elif tag in {"br", "p", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def strip_html(value):
    if not value:
        return ""
    parser = _Stripper()
    try:
        parser.feed(value)
        parser.close()
        text = "".join(parser.parts)
    except Exception:
        text = re.sub(r"<[^>]+>", " ", value)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def clean_title(value):
    text = strip_html(value)
    return text[:200]


def make_excerpt(content, title):
    """短摘要：去掉 HTML，去掉与标题重复的开头，截断到 EXCERPT_LIMIT 字。"""
    text = strip_html(content)
    # 线报酷部分正文把标题去掉空格后重复一遍，先去掉这段重复
    compact_title = re.sub(r"\s+", "", title or "")
    if compact_title:
        compact_text = re.sub(r"\s+", "", text)
        if compact_text.startswith(compact_title) and compact_text != compact_title:
            seen, idx = 0, 0
            while idx < len(text) and seen < len(compact_title):
                if not text[idx].isspace():
                    seen += 1
                idx += 1
            text = text[idx:].strip()
    text = re.sub(r"本主题由\s*\S+\s*于\s*[\d\- :]+\s*审核通过", "", text).strip()
    text = re.sub(r"^(\.\.\.\s*)+", "", text)
    t = (title or "").strip()
    if t and text.startswith(t):
        text = text[len(t):].strip(" ，,。:：-")
    if not text or text == t:
        return ""
    if len(text) > EXCERPT_LIMIT:
        text = text[:EXCERPT_LIMIT].rstrip() + "…"
    return text


def canonical_url(url):
    if not url:
        return ""
    url = html.unescape(url.strip())
    parts = urlsplit(url)
    scheme = parts.scheme.lower() or "https"
    host = parts.netloc.lower()
    path = parts.path.rstrip("/") or "/"
    query = "&".join(q for q in parts.query.split("&") if q and not TRACKING_PARAMS.match(q.split("=")[0]))
    fragment = "" if parts.fragment.startswith("reply") else parts.fragment
    return urlunsplit((scheme, host, path, query, fragment))


def normalize_title(title):
    text = (title or "").lower()
    text = re.sub(r"[\s\W_]+", "", text)
    return text


def iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_unix(value):
    try:
        return datetime.fromtimestamp(int(value), UTC)
    except (TypeError, ValueError, OSError):
        return None


def parse_beijing_text(value):
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=BEIJING)
    except (AttributeError, ValueError):
        return None


def parse_rfc822(value):
    try:
        dt = parsedate_to_datetime(value.strip())
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (AttributeError, TypeError, ValueError):
        return None


PRICE_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:元|亓|圆)")


def extract_price(value, title=""):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"\d+(?:\.\d+)?", value)
        if m:
            return float(m.group(0))
    m = PRICE_RE.search(title or "")
    return float(m.group(1)) if m else None


def deal_id(source_id, url, native_id=None):
    if native_id is not None and str(native_id).strip():
        return f"{source_id}:{native_id}"
    return f"{source_id}:{hashlib.sha1(canonical_url(url).encode()).hexdigest()[:12]}"


def make_deal(*, source, url, title, native_id=None, content="", price=None, published=None,
              channel=None, original_url=None):
    title = clean_title(title)
    url = canonical_url(url)
    if not title or not url.startswith(("http://", "https://")):
        return None
    deal = {
        "id": deal_id(source["id"], url, native_id),
        "title": title,
        "url": url,
        "source": source["name"],
        "source_id": source["id"],
        "source_url": source.get("home"),
        "channel": channel,
        "category": None,
        "price": extract_price(price, title),
        "published_at": iso(published),
        "excerpt": make_excerpt(content, title),
    }
    if original_url:
        deal["original_url"] = canonical_url(original_url)
    return deal


# ---------------------------------------------------------------- parsers
def parse_xianbao_json(body, source, channel=None):
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("code") not in (0, None):
        raise ValueError(f"线报酷接口返回异常：code={data.get('code') if isinstance(data, dict) else '?'} {data.get('msg', '') if isinstance(data, dict) else ''}".strip())
    items = ((data.get("data") or {}).get("items")) or []
    deals = []
    for item in items:
        published = parse_unix(item.get("published_at")) or parse_beijing_text(item.get("published_text"))
        category = item.get("category")
        chan = category.get("name") if isinstance(category, dict) else channel
        deal = make_deal(source=source, url=item.get("url"), title=item.get("title"), native_id=item.get("id"),
                         content=item.get("content") or "", price=item.get("price"), published=published,
                         channel=chan or channel)
        if deal:
            deals.append(deal)
    return deals


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_rss(body, source, channel=None):
    root = ET.fromstring(body)
    deals = []
    for item in root.iter():
        if _local(item.tag) != "item":
            continue
        fields = {_local(child.tag): (child.text or "") for child in item}
        link = fields.get("link") or fields.get("guid") or ""
        native = None
        m = re.search(r"/(\d+)\.html$", link)
        if m:
            native = m.group(1)
        desc = fields.get("description", "")
        deal = make_deal(source=source, url=link, title=fields.get("title"), native_id=native,
                         content="" if strip_html(desc) == clean_title(fields.get("title")) else desc,
                         published=parse_rfc822(fields.get("pubDate")),
                         channel=fields.get("category") or channel)
        if deal:
            deals.append(deal)
    return deals


def parse_atom(body, source, channel=None):
    root = ET.fromstring(body)
    deals = []
    for entry in root:
        if _local(entry.tag) != "entry":
            continue
        title, link, published, content, native = "", "", None, "", None
        for child in entry:
            name = _local(child.tag)
            if name == "title":
                title = "".join(child.itertext())
            elif name == "link" and child.get("rel", "alternate") == "alternate":
                link = child.get("href", "")
            elif name == "published":
                published = parse_iso((child.text or "").strip())
            elif name == "updated" and published is None:
                published = parse_iso((child.text or "").strip())
            elif name in {"content", "summary"} and not content:
                content = "".join(child.itertext())
            elif name == "id":
                m = re.search(r"/t/(\d+)", child.text or "")
                native = m.group(1) if m else None
        deal = make_deal(source=source, url=link, title=title, native_id=native, content=content,
                         published=published, channel=channel)
        if deal:
            deals.append(deal)
    return deals


class _TelegramPreview(HTMLParser):
    """解析 t.me/s/<channel> 公开预览页，只取每条消息的文字、时间和链接。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.messages = []
        self.current = None
        self.text_depth = 0
        self.depth = 0
        self.text_level = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "div":
            self.depth += 1
            if "tgme_widget_message" in classes and attrs.get("data-post"):
                self.current = {"post": attrs["data-post"], "text": [], "datetime": None, "links": []}
            if self.current is not None and "tgme_widget_message_text" in classes and self.text_level is None:
                self.text_level = self.depth
        if self.current is not None:
            if tag == "time" and attrs.get("datetime"):
                self.current["datetime"] = attrs["datetime"]
            if tag == "a" and self.text_level is not None and attrs.get("href"):
                self.current["links"].append(attrs["href"])
            if tag == "br" and self.text_level is not None:
                self.current["text"].append(" ")

    def handle_endtag(self, tag):
        if tag == "div":
            if self.text_level is not None and self.depth == self.text_level:
                self.text_level = None
            if self.current is not None and self.text_level is None and self.depth <= 2:
                pass
            self.depth -= 1

    def handle_data(self, data):
        if self.current is not None and self.text_level is not None:
            self.current["text"].append(data)

    def close(self):
        super().close()


def parse_telegram_preview(body, source, channel=None):
    # 以 data-post 切分消息块，逐块提取文字、时间和外链，避免依赖嵌套层级。
    deals = []
    blocks = re.split(r'(?=<div class="tgme_widget_message[ "][^>]*data-post=)', body)
    for block in blocks:
        m = re.search(r'data-post="([^"]+)"', block)
        if not m:
            continue
        post = m.group(1)
        tm = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        published = parse_iso(tm.group(1)) if tm else None
        text_html = ""
        tm2 = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if tm2:
            text_html = tm2.group(1)
        text = strip_html(text_html)
        if not text:
            continue
        links = [html.unescape(h) for h in re.findall(r'href="(https?://[^"]+)"', text_html)]
        original = next((h for h in links if "t.me/" not in h), None)
        title = text
        if original:
            title = title.replace(original, "").strip()
        title = title[:120]
        deal = make_deal(source=source, url=f"https://t.me/{post}", title=title, native_id=post.replace("/", "-"),
                         content=text if text != title else "", published=published, channel=channel,
                         original_url=original)
        if deal:
            deals.append(deal)
    return deals


def parse_yangmao_json(body, source, channel=None):
    data = json.loads(body)
    items = data.get("items") or []
    deals = []
    for item in items:
        category = item.get("category")
        chan = category.get("name") if isinstance(category, dict) else channel
        published = parse_unix(item.get("published_at")) or parse_iso(item.get("published"))
        deal = make_deal(source=source, url=item.get("url"), title=item.get("title"),
                         content=item.get("content") or "", price=item.get("price"), published=published,
                         channel=chan or channel)
        if deal:
            deals.append(deal)
    return deals


PARSERS = {
    "xianbao_json": parse_xianbao_json,
    "rss": parse_rss,
    "atom": parse_atom,
    "telegram_preview": parse_telegram_preview,
    "yangmao_json": parse_yangmao_json,
}


def looks_like_gate(body):
    head = body[:4000]
    return ("访问确认" in head and "线报酷" in head) or "Just a moment..." in head or "cf-challenge" in head


# ---------------------------------------------------------------- classify / dedupe
def keyword_hit(keyword, text):
    """关键词匹配：英文关键词要求前后不是字母或数字（避免 api 命中 capital）；
    以数字开头的关键词要求前面不是数字（避免 0元 命中 10元）。"""
    kw = keyword.lower()
    if not kw:
        return False
    pattern = re.escape(kw)
    if kw[0].isascii() and kw[0].isalnum():
        pattern = r"(?<![a-z0-9])" + pattern
    elif kw[0].isdigit():
        pattern = r"(?<!\d)" + pattern
    if kw[-1].isascii() and kw[-1].isalnum():
        pattern = pattern + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def classify(deal, rules):
    """按标题分类；标题很短（少于 6 个字，如「瑞幸」）时再参考摘要。"""
    title = (deal.get("title") or "").lower()
    excerpt = (deal.get("excerpt") or "").lower() if len(normalize_title(deal.get("title"))) < 6 else ""
    for field in (title, excerpt):
        if not field:
            continue
        for cat in rules.get("categories", []):
            for kw in cat.get("keywords", []):
                if keyword_hit(kw, field):
                    return cat["name"]
    return rules.get("fallback", "其他")


def is_excluded(deal, rules):
    text = f"{deal.get('title', '')} {deal.get('excerpt', '')}".lower()
    return any(word.lower() in text for word in rules.get("exclude", []) if word)


def _richness(deal):
    return (1 if deal.get("excerpt") else 0) + (1 if deal.get("price") is not None else 0)


def dedupe(deals):
    """按 id、规范化 URL、规范化标题依次去重；保留信息更完整的一条，并合并频道名。"""
    kept = []
    index = {}

    def keys(d):
        ks = [("id", d["id"]), ("url", canonical_url(d["url"]))]
        nt = normalize_title(d["title"])
        if len(nt) >= 6:
            ks.append(("title", nt))
        if d.get("original_url"):
            ks.append(("url", canonical_url(d["original_url"])))
        return ks

    for deal in deals:
        ks = keys(deal)
        hit = next((index[k] for k in ks if k in index), None)
        if hit is None:
            kept.append(deal)
            for k in ks:
                index[k] = deal
            continue
        channels = [c for c in [hit.get("channel")] + hit.get("channels", []) + [deal.get("channel")] if c]
        winner, loser = (deal, hit) if _richness(deal) > _richness(hit) else (hit, deal)
        merged = dict(winner)
        merged["first_seen_at"] = min([x for x in (hit.get("first_seen_at"), deal.get("first_seen_at")) if x] or [None]) if (hit.get("first_seen_at") or deal.get("first_seen_at")) else None
        if merged["first_seen_at"] is None:
            merged.pop("first_seen_at")
        # 保留最早出现的 id，避免同一条线报在两次采集间换 id
        merged["id"] = hit["id"]
        if merged.get("published_at") is None:
            merged["published_at"] = loser.get("published_at")
        extra = sorted({c for c in channels if c != merged.get("channel")})
        if extra:
            merged["channels"] = extra
        position = kept.index(hit)
        kept[position] = merged
        for k, v in list(index.items()):
            if v is hit:
                index[k] = merged
        for k in keys(merged) + ks:
            index[k] = merged
    return kept


def sort_key(deal):
    return deal.get("published_at") or deal.get("first_seen_at") or ""


# ---------------------------------------------------------------- merge
def merge(previous, fetched, statuses, rules, now, retention=None):
    """previous: 上次 deals.json 内容；fetched: {source_id: [deals]}；statuses: {source_id: {...}}。
    源失败时保留该源上次的数据。返回新的 deals.json 内容。"""
    retention = retention or {}
    prev_deals = previous.get("deals", []) if previous else []
    had_previous = bool(previous and previous.get("generatedAt"))
    prev_by_id = {d["id"]: d for d in prev_deals}
    prev_by_url = {canonical_url(d["url"]): d for d in prev_deals}

    fresh = []
    for source_id, deals in fetched.items():
        fresh.extend(deals)
    fresh = dedupe(fresh)

    result = []
    seen_prev = set()
    new_ids = []
    for deal in fresh:
        old = prev_by_id.get(deal["id"]) or prev_by_url.get(canonical_url(deal["url"]))
        deal = dict(deal)
        if old:
            seen_prev.add(old["id"])
            deal["id"] = old["id"]
            deal["first_seen_at"] = old.get("first_seen_at") or now
            if not deal.get("excerpt") and old.get("excerpt"):
                deal["excerpt"] = old["excerpt"]
            if deal.get("price") is None and old.get("price") is not None:
                deal["price"] = old["price"]
        else:
            deal["first_seen_at"] = now
            if had_previous:
                new_ids.append(deal["id"])
        deal["checked_at"] = now
        result.append(deal)

    # 上次有、这次没抓到的：继续保留（直到超过保留期）；失败源的旧数据原样保留 checked_at
    for old in prev_deals:
        if old["id"] in seen_prev or any(d["id"] == old["id"] for d in result):
            continue
        old = dict(old)
        status = statuses.get(old.get("source_id"), {})
        if status.get("status") == "ok":
            old["checked_at"] = now
        result.append(old)

    result = dedupe(result)
    for deal in result:
        deal["category"] = classify(deal, rules)
    result = [d for d in result if not is_excluded(d, rules)]

    max_age = retention.get("maxAgeDays")
    if max_age:
        cutoff = iso(parse_iso(now) - timedelta(days=max_age))
        result = [d for d in result if (d.get("published_at") or d.get("first_seen_at") or now) >= cutoff
                  or (d.get("first_seen_at") or now) >= cutoff]
    result.sort(key=sort_key, reverse=True)
    max_items = retention.get("maxItems")
    if max_items:
        result = result[:max_items]
    kept_ids = {d["id"] for d in result}
    new_ids = [i for i in new_ids if i in kept_ids]

    counts = {}
    for d in result:
        counts[d["category"]] = counts.get(d["category"], 0) + 1

    return {
        "generatedAt": now,
        "previousGeneratedAt": previous.get("generatedAt") if previous else None,
        "hasPreviousSnapshot": had_previous,
        "newIds": new_ids,
        "categories": [c["name"] for c in rules.get("categories", [])] + [rules.get("fallback", "其他")],
        "categoryCounts": counts,
        "count": len(result),
        "deals": result,
    }
