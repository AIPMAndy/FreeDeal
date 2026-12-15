#!/usr/bin/env python3
"""FreeDeal 采集器：读取公开、免登录的线报接口，归一化、分类、去重后写入 data/deals.json 与 data/status.json。

- 只请求 data/sources.json 中 enabled=true 的源；可选源默认关闭。
- 同一站点的请求之间至少间隔 minIntervalSeconds 秒，并带 ETag 条件请求，远低于线报酷 60 次/分的限制。
- 某个源失败时保留它上次的数据，并在 status.json 标记 unavailable。
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freedeal_core as core  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_json(path, fallback=None):
    path = Path(path)
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return fallback


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


class HttpFetcher:
    """带 ETag 缓存与限速的标准库抓取器。"""

    def __init__(self, options, cache):
        self.options = options
        self.cache = cache
        self.last_request = 0.0
        self.requests = 0

    def __call__(self, url):
        wait = self.options.get("minIntervalSeconds", 1.5) - (time.monotonic() - self.last_request)
        if self.last_request and wait > 0:
            time.sleep(wait)
        headers = {
            "User-Agent": self.options.get("userAgent", "FreeDeal/0.1"),
            "Accept": "application/json, application/rss+xml, application/atom+xml, text/html;q=0.8, */*;q=0.5",
        }
        cached = self.cache.get(url)
        if cached and cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        request = urllib.request.Request(url, headers=headers)
        self.last_request = time.monotonic()
        self.requests += 1
        try:
            with urllib.request.urlopen(request, timeout=self.options.get("timeoutSeconds", 25)) as response:
                raw = response.read(self.options.get("maxBytes", 3_000_000) + 1)
                if len(raw) > self.options.get("maxBytes", 3_000_000):
                    raise ValueError("响应超过大小上限")
                body = raw.decode(response.headers.get_content_charset() or "utf-8", "replace")
                etag = response.headers.get("ETag")
                if etag:
                    self.cache[url] = {"etag": etag, "body": body}
                return body
        except urllib.error.HTTPError as error:
            if error.code == 304 and cached and "body" in cached:
                return cached["body"]
            raise


def collect_source(source, fetcher):
    deals, endpoints, errors = [], [], []
    for endpoint in source.get("endpoints", []):
        url = endpoint["url"]
        record = {"url": url, "channel": endpoint.get("channel")}
        try:
            try:
                body = fetcher(url)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if isinstance(error, urllib.error.HTTPError):
                    raise
                # 网络瞬断时只重试一次，仍失败就按该接口失败处理
                print(f"RETRY {url}: {error}", file=sys.stderr)
                body = fetcher(url)
            if core.looks_like_gate(body):
                raise ValueError("返回了访问确认 / 挑战页，未尝试绕过")
            parser = core.PARSERS[endpoint["format"]]
            parsed = parser(body, source, endpoint.get("channel"))
            record.update(status="ok", items=len(parsed))
            deals.extend(parsed)
        except urllib.error.HTTPError as error:
            record.update(status="error", error=f"HTTP {error.code}")
            errors.append(f"{url}: HTTP {error.code}")
        except Exception as error:  # 网络错误、解析错误都视为该接口失败
            record.update(status="error", error=f"{type(error).__name__}: {error}"[:200])
            errors.append(f"{url}: {type(error).__name__}: {error}"[:220])
        endpoints.append(record)
    ok = [e for e in endpoints if e["status"] == "ok"]
    if ok and len(ok) == len(endpoints):
        status = "ok"
    elif ok:
        status = "partial"
    else:
        status = "unavailable"
    return deals, {"status": status, "endpoints": endpoints, "errors": errors, "fetched": len(deals)}


def run(sources_cfg, rules, previous, previous_status, fetcher, now):
    previous_status = previous_status or {}
    old_sources = {s["id"]: s for s in previous_status.get("sources", [])}
    fetched, statuses = {}, {}
    source_records = []
    for source in sources_cfg.get("sources", []):
        old = old_sources.get(source["id"], {})
        record = {"id": source["id"], "name": source["name"], "home": source.get("home"),
                  "enabled": bool(source.get("enabled")), "primary": bool(source.get("primary"))}
        if not source.get("enabled"):
            record.update(status="disabled", reason=source.get("reason"))
            source_records.append(record)
            continue
        deals, result = collect_source(source, fetcher)
        if result["status"] == "unavailable":
            record.update(result, checkedAt=now, lastSuccessAt=old.get("lastSuccessAt"),
                          note="采集失败，保留上次数据")
        else:
            record.update(result, checkedAt=now, lastSuccessAt=now)
            fetched[source["id"]] = deals
        statuses[source["id"]] = record
        source_records.append(record)

    data = core.merge(previous or {}, fetched, statuses, rules, now, sources_cfg.get("retention"))
    status = {
        "generatedAt": now,
        "requests": getattr(fetcher, "requests", None),
        "sources": source_records,
        "totalDeals": data["count"],
        "newDeals": len(data["newIds"]),
        "categoryCounts": data["categoryCounts"],
    }
    enabled = [r for r in source_records if r["enabled"]]
    all_failed = bool(enabled) and all(r["status"] == "unavailable" for r in enabled)
    return data, status, all_failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=DATA / "sources.json")
    parser.add_argument("--rules", type=Path, default=DATA / "rules.json")
    parser.add_argument("--output", type=Path, default=DATA / "deals.json")
    parser.add_argument("--status", type=Path, default=DATA / "status.json")
    parser.add_argument("--cache", type=Path, default=DATA / ".cache" / "http_cache.json")
    args = parser.parse_args()

    sources_cfg = load_json(args.sources)
    rules = load_json(args.rules)
    previous = load_json(args.output, {}) or {}
    previous_status = load_json(args.status, {}) or {}
    cache = load_json(args.cache, {}) or {}
    fetcher = HttpFetcher(sources_cfg.get("request", {}), cache)
    now = core.iso(datetime.now(timezone.utc))

    data, status, all_failed = run(sources_cfg, rules, previous, previous_status, fetcher, now)
    write_json(args.output, data)
    write_json(args.status, status)
    write_json(args.cache, cache)

    for record in status["sources"]:
        line = f"{record['status']:>11}  {record['name']}"
        if record.get("fetched") is not None:
            line += f"  抓到 {record['fetched']} 条"
        if record.get("errors"):
            line += "  " + "; ".join(record["errors"])
        print(line)
    print(f"共 {data['count']} 条；本次新增 {len(data['newIds'])} 条；请求 {status['requests']} 次；核对时间 {now}")
    print("分类：" + "，".join(f"{k} {v}" for k, v in data["categoryCounts"].items()))
    return 1 if all_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
