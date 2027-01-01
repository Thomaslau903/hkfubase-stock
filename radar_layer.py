#!/usr/bin/env python3
"""
Horizon-Inspired Information Radar Layer (radar_layer.py)
Focus: X (Twitter) + Bilingual (CN/EN) Tech & Stock Hot Discussions
Topics: AI, Robotics, Cybersecurity, Elon Musk (@elonmusk), Serenity / 白毛股神 (@aleabitoreddit), Hot Markets & Tech.

Runtime: Python 3.11+ standard library ONLY (zero third-party pip packages, zero paid API keys required).
Optional Upgrade Env Vars (if user later provides them):
  - TWITTERAPI_IO_KEY : twitterapi.io live X search & user timeline
  - X_BEARER_TOKEN    : Official X API v2 recent search
  - APIFY_API_TOKEN   : Thysrael/Horizon native Apify altimis/scweet actor
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CACHE_PATH = BASE_DIR / "cache" / "radar_cache.json"
DEFAULT_AI_BRIEF_PATH = BASE_DIR / "reports" / "radar" / "latest_ai_brief.json"
DEFAULT_CONFIG_PATH = BASE_DIR / "config" / "radar.json"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Per-host politeness pacing (prevents 429 on Google News RSS / HN / Telegram)
_HOST_LOCK = threading.Lock()
_HOST_NEXT_TS: dict[str, float] = {}
_HOST_MIN_INTERVAL = {
    "news.google.com": 0.25,
    "hn.algolia.com": 0.2,
    "t.me": 0.35,
    "api-one-wscn.awtmt.com": 0.3,
}

# Ticker alias mapping -> canonical symbol or US cashtag
TICKER_ALIASES: list[tuple[str, str]] = [
    (r"\$NVDA\b|\bNVIDIA\b|英伟达|輝達", "US:NVDA"),
    (r"\$TSLA\b|\bTESLA\b|特斯拉", "US:TSLA"),
    (r"\$AAPL\b|\bAPPLE\b|苹果公司", "US:AAPL"),
    (r"\$MSFT\b|\bMICROSOFT\b|微软", "US:MSFT"),
    (r"\$GOOGL?\b|\bALPHABET\b|\bGEMINI\b|谷歌", "US:GOOGL"),
    (r"\$META\b|\bMETA AI\b", "US:META"),
    (r"\$AMZN\b|\bAMAZON\b|亚马逊", "US:AMZN"),
    (r"\$AVGO\b|\bBROADCOM\b|博通", "US:AVGO"),
    (r"\$AMD\b", "US:AMD"),
    (r"\$TSM\b|\bTSMC\b|台积电", "US:TSM"),
    (r"\$PLTR\b|\bPALANTIR\b", "US:PLTR"),
    (r"\$CRWD\b|\bCROWDSTRIKE\b", "US:CRWD"),
    (r"\$PANW\b|\bPALO ALTO\b", "US:PANW"),
    (r"\$NET\b|\bCLOUDFLARE\b", "US:NET"),
    (r"\$FTNT\b|\bFORTINET\b", "US:FTNT"),
    (r"\$ZS\b|\bZSCALER\b", "US:ZS"),
    (r"\$AXTI\b|\bAXT INC\b", "US:AXTI"),
    (r"\$SIVE\b|\bSIVERS\b", "US:SIVE"),
    (r"\$COHR\b|\bCOHERENT\b", "US:COHR"),
    (r"\$AAOI\b|\bAPPLIED OPTOELECTRONICS\b", "US:AAOI"),
    (r"\$LITE\b|\bLUMENTUM\b", "US:LITE"),
    (r"\$BABA\b|\bALIBABA\b|阿里巴巴|阿里", "US:BABA"),
    (r"\$QQQ\b", "US:QQQ"),
    (r"\$SPY\b", "US:SPY"),
    (r"腾讯|TENCENT|00700", "HK:00700"),
    (r"小米|XIAOMI|01810", "HK:01810"),
    (r"宁德时代|CATL|300750", "SZ:300750"),
    (r"贵州茅台|茅台|600519", "SH:600519"),
    (r"绿的谐波|688017", "SH:688017"),
    (r"三花智控|002050", "SZ:002050"),
    (r"拓普集团|601689", "SH:601689"),
]
_COMPILED_TICKER_PATTERNS = [(re.compile(pat, re.IGNORECASE), sym) for pat, sym in TICKER_ALIASES]

HIGH_SIGNAL_TERMS = [
    "breakthrough", "zero-day", "0-day", "cve-", "ransomware", "shortage", "earnings",
    "guidance", "ipo", "acquisition", "launch", "unveiled", "release", "benchmark",
    "optimus", "grok 5", "grok", "claude", "gpt-5", "blackwell", "rubin", "capex",
    "substrate", "optical", "humanoid", "autonomous", "solid state", "cybersecurity",
    "重磅", "首发", "突破", "财报", "业绩", "短缺", "量产", "人形机器人", "漏洞",
    "零日", "融资", "上市", "开源", "算力", "光模块", "磷化铟", "涨停", "看涨", "看空",
]

NOISE_TERMS = [
    "airdrop", "giveaway", "retweet to win", "follow & rt", "casino", "promo code",
    "click here to claim", "free followers", "dm for promo", "whatsapp", "trading group",
    "free signals", "alert group", "join my telegram", "discord group", "stock picks group",
    "link in bio", "signal group", "100x gem", "private group", "抽奖", "转发抽奖", "博彩",
    "加微信", "免费进群", "领牛股", "私信领取", "免费荐股",
]

DEFAULT_RADAR_CONFIG: dict[str, Any] = {
    "schemaVersion": 2,
    "enabled": True,
    "windowHours": 12,
    "fallbackWindowHours": 48,
    "cacheTtlSeconds": 1800,
    "maxItems": 72,
    "minScore": 5.2,
    "topics": [
        {"id": "ai", "label": "人工智能", "en": "AI", "keywords": ["ai", "llm", "openai", "anthropic", "claude", "gemini", "grok", "nvidia", "人工智能", "大模型", "算力", "英伟达", "芯片"]},
        {"id": "robotics", "label": "机器人", "en": "Robotics", "keywords": ["robot", "robotics", "humanoid", "optimus", "unitree", "figure", "人形机器人", "机器人", "具身智能", "宇树", "绿的谐波"]},
        {"id": "cybersecurity", "label": "网络安全", "en": "Cybersecurity", "keywords": ["cybersecurity", "zero-day", "cve-", "ransomware", "crowdstrike", "palo alto", "cloudflare", "网络安全", "漏洞", "黑客"]},
        {"id": "musk", "label": "马斯克", "en": "Elon Musk", "keywords": ["elonmusk", "elon musk", "musk", "xai", "grok", "tesla", "spacex", "starlink", "马斯克", "特斯拉"]},
        {"id": "baimao", "label": "白毛股神", "en": "Serenity (@aleabitoreddit)", "keywords": ["aleabitoreddit", "白毛股神", "serenity", "瓶颈猎人", "axti", "sive", "inp", "optical shortage", "光芯片"]},
        {"id": "hot_markets", "label": "股市科技热议", "en": "Markets & Tech", "keywords": ["stock", "earnings", "nasdaq", "ipo", "美股", "a股", "港股", "财报", "腾讯", "阿里"]},
    ],
    "trackedXAccounts": [
        {"handle": "elonmusk", "label": "Elon Musk (马斯克)", "topic": "musk", "lang": "en", "windowDays": 3, "priority": 10},
        {"handle": "aleabitoreddit", "label": "白毛股神 Serenity", "topic": "baimao", "lang": "en", "windowDays": 14, "priority": 10},
        {"handle": "sama", "label": "Sam Altman", "topic": "ai", "lang": "en", "windowDays": 4, "priority": 8},
        {"handle": "karpathy", "label": "Andrej Karpathy", "topic": "ai", "lang": "en", "windowDays": 5, "priority": 8},
        {"handle": "Tesla_Optimus", "label": "Tesla Optimus", "topic": "robotics", "lang": "en", "windowDays": 5, "priority": 9},
    ],
    "sources": {
        "xDirectIndex": {"enabled": True},
        "googleNewsBilingual": {"enabled": True},
        "hackerNews": {"enabled": True, "minPoints": 35},
        "telegram": {"enabled": True, "channels": ["zaihuapd"]},
        "rss": [
            {"id": "thn_cyber", "name": "The Hacker News", "url": "https://feeds.feedburner.com/TheHackersNews", "topic": "cybersecurity", "lang": "en", "enabled": True},
            {"id": "tc_ai", "name": "TechCrunch AI", "url": "https://techcrunch.com/category/artificial-intelligence/feed/", "topic": "ai", "lang": "en", "enabled": True},
            {"id": "qbitai", "name": "量子位", "url": "https://www.qbitai.com/feed", "topic": "ai", "lang": "zh", "enabled": True},
        ],
        "wallstreetcnLive": {"enabled": True},
    },
}


# ---------------------------------------------------------------------------
# HTTP & Text Utilities
# ---------------------------------------------------------------------------


def _pace_host(url: str) -> None:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    interval = _HOST_MIN_INTERVAL.get(host, 0.0)
    if interval <= 0:
        return
    with _HOST_LOCK:
        now = time.monotonic()
        nxt = _HOST_NEXT_TS.get(host, 0.0)
        wait = max(0.0, nxt - now)
        _HOST_NEXT_TS[host] = max(now, nxt) + interval
    if wait > 0:
        time.sleep(min(wait, 1.5))


def _http_get_text(url: str, timeout: float = 10.0, headers: dict[str, str] | None = None) -> str:
    _pace_host(url)
    hdrs = {
        "User-Agent": BROWSER_UA,
        "Accept": "application/json, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read(2 * 1024 * 1024)
        return raw.decode("utf-8", errors="replace")


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>", " ", raw, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _detect_lang(text: str) -> str:
    if not text:
        return "en"
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    if cjk >= 4 or (len(text) > 0 and cjk / max(1, len(text)) >= 0.08):
        return "zh"
    return "en"


def _parse_pub_utc(raw: str | int | float | None) -> dt.datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        try:
            ts = float(raw)
            if ts > 1e12:
                ts /= 1000.0
            return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)
        except Exception:
            return None
    s = str(raw).strip()
    if not s:
        return None
    # Try RFC 2822 (RSS pubDate)
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d is not None:
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d.astimezone(dt.timezone.utc)
    except Exception:
        pass
    # Try ISO 8601
    try:
        iso = s.replace("Z", "+00:00")
        d = dt.datetime.fromisoformat(iso)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc)
    except Exception:
        pass
    return None


def _safe_url(url: str) -> str:
    u = str(url or "").strip()
    if u.startswith("https://") or u.startswith("http://"):
        return u
    return ""


def _clean_title(title: str, publisher: str = "") -> tuple[str, str]:
    t = _strip_html(title)
    pub = _strip_html(publisher)
    # Strip Google News trailing " - Publisher" or " - X"
    m = re.match(r"^(.*)\s+-\s+([^-]{1,42})$", t)
    if m:
        candidate_title = m.group(1).strip()
        candidate_pub = m.group(2).strip()
        if len(candidate_title) >= 12:
            t = candidate_title
            if not pub:
                pub = candidate_pub
    # Strip trailing bare t.co links from tweet titles
    t = re.sub(r"\s*https?://t\.co/\w+\s*", " ", t).strip()
    t = re.sub(r"\s+", " ", t).strip()
    return t, pub


def _extract_tickers(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for pat, sym in _COMPILED_TICKER_PATTERNS:
        if pat.search(text) and sym not in seen:
            seen.add(sym)
            found.append(sym)
    # Also pick explicit cashtags like $NVDA, $AXTI
    for m in re.finditer(r"\$([A-Z]{2,5})\b", text):
        sym = f"US:{m.group(1).upper()}"
        if sym not in seen and m.group(1).upper() not in ("USD", "EUR", "CNY", "HKD", "GDP", "API"):
            seen.add(sym)
            found.append(sym)
    return found[:6]


def _extract_handles(text: str) -> list[str]:
    handles: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"@([A-Za-z0-9_]{2,20})\b", text):
        h = m.group(1)
        hl = h.lower()
        if hl not in seen:
            seen.add(hl)
            handles.append(f"@{h}")
    return handles[:4]


def _norm_tokens(text: str) -> set[str]:
    s = re.sub(r"https?://\S+", " ", text.lower())
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s)
    words = [w for w in s.split() if len(w) >= 2]
    # Add CJK bigrams for Chinese deduplication
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", s))
    bigrams = [cjk[i : i + 2] for i in range(max(0, len(cjk) - 1))]
    return set(words) | set(bigrams)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    return inter / float(len(a | b))


# ---------------------------------------------------------------------------
# Feed Scrapers (Pure Stdlib)
# ---------------------------------------------------------------------------


def _parse_rss_xml(xml_text: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    # RSS 2.0 <item>
    for el in root.findall(".//item"):
        title = el.findtext("title") or ""
        link = el.findtext("link") or ""
        pub_date = el.findtext("pubDate") or el.findtext("{http://purl.org/dc/elements/1.1/}date") or ""
        desc = el.findtext("description") or ""
        src_el = el.find("source")
        src_name = (src_el.text if src_el is not None and src_el.text else "") or ""
        src_url = (src_el.attrib.get("url", "") if src_el is not None else "") or ""
        items.append({
            "title": title,
            "url": link,
            "published": pub_date,
            "summary": desc,
            "publisher": src_name,
            "publisherUrl": src_url,
        })

    # Atom <entry>
    if not items:
        ns = "{http://www.w3.org/2005/Atom}"
        for el in root.findall(f".//{ns}entry") or root.findall(".//entry"):
            title = el.findtext(f"{ns}title") or el.findtext("title") or ""
            link = ""
            for lnk in list(el.findall(f"{ns}link")) + list(el.findall("link")):
                href = lnk.attrib.get("href", "")
                if href:
                    link = href
                    break
            pub_date = (
                el.findtext(f"{ns}published")
                or el.findtext(f"{ns}updated")
                or el.findtext("published")
                or el.findtext("updated")
                or ""
            )
            desc = (
                el.findtext(f"{ns}summary")
                or el.findtext(f"{ns}content")
                or el.findtext("summary")
                or ""
            )
            items.append({
                "title": title,
                "url": link,
                "published": pub_date,
                "summary": desc,
                "publisher": "",
                "publisherUrl": "",
            })
    return items


def _fetch_gnews_query(
    channel_id: str,
    query: str,
    hl: str,
    gl: str,
    ceid: str,
    source_type: str,
    source_label: str,
    default_topic: str = "",
    author_handle: str = "",
    author_label: str = "",
    priority_boost: float = 0.0,
    max_items: int = 20,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": query, "hl": hl, "gl": gl, "ceid": ceid})
    )
    out: list[dict[str, Any]] = []
    try:
        xml_txt = _http_get_text(url, timeout=10.0)
        raw_items = _parse_rss_xml(xml_txt)
        for it in raw_items[:max_items]:
            title, pub = _clean_title(it.get("title", ""), it.get("publisher", ""))
            if not title or len(title) < 10:
                continue
            # Skip pure t.co or empty placeholders
            if re.fullmatch(r"(https?://\S+|\s*-\s*X\s*)", title, flags=re.IGNORECASE):
                continue
            summary = _strip_html(it.get("summary", ""))
            # Google News description repeats the title as an anchor; avoid redundant duplication
            if summary.lower().startswith(title[:30].lower()):
                summary = ""
            pub_dt = _parse_pub_utc(it.get("published"))
            is_x = (
                source_type == "x"
                or pub.lower() in ("x", "twitter", "x.com")
                or "x.com" in (it.get("publisherUrl") or "").lower()
            )
            eff_source_type = "x" if is_x else source_type
            eff_source_label = "X (Twitter)" if is_x else (pub or source_label)
            out.append({
                "title": title,
                "summary": summary[:280],
                "url": _safe_url(it.get("url", "")),
                "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                "_pubDt": pub_dt,
                "sourceType": eff_source_type,
                "sourceName": eff_source_label,
                "channelId": channel_id,
                "authorHandle": author_handle,
                "authorLabel": author_label,
                "defaultTopic": default_topic,
                "priorityBoost": priority_boost,
                "engagement": {},
            })
        return out, {
            "id": channel_id,
            "name": source_label,
            "type": source_type,
            "status": "ok",
            "fetched": len(out),
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    except Exception as exc:
        return [], {
            "id": channel_id,
            "name": source_label,
            "type": source_type,
            "status": "degraded",
            "fetched": 0,
            "error": str(exc)[:120],
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }


def _fetch_optional_x_api(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Optional paid/token X API upgrade (TWITTERAPI_IO_KEY or X_BEARER_TOKEN). Zero-op if unset."""
    t0 = time.perf_counter()
    tw_io_key = os.environ.get("TWITTERAPI_IO_KEY", "").strip()
    x_bearer = os.environ.get("X_BEARER_TOKEN", "").strip()

    if tw_io_key:
        out: list[dict[str, Any]] = []
        accounts = [a.get("handle", "") for a in (cfg.get("trackedXAccounts") or []) if a.get("handle")]
        q = "(" + " OR ".join(f"from:{h}" for h in accounts[:6]) + ") OR (AI robotics cybersecurity NVDA TSLA)"
        url = (
            "https://api.twitterapi.io/twitter/tweet/advanced_search?"
            + urllib.parse.urlencode({"query": q, "queryType": "Latest"})
        )
        try:
            raw = _http_get_text(url, timeout=12.0, headers={"X-API-Key": tw_io_key})
            data = json.loads(raw)
            for tw in (data.get("tweets") or [])[:30]:
                txt = _strip_html(tw.get("text") or "")
                if len(txt) < 12:
                    continue
                author = (tw.get("author") or {}).get("userName") or ""
                pub_dt = _parse_pub_utc(tw.get("createdAt"))
                out.append({
                    "title": txt[:180],
                    "summary": txt[:320] if len(txt) > 180 else "",
                    "url": _safe_url(tw.get("url") or (f"https://x.com/{author}/status/{tw.get('id')}" if author and tw.get("id") else "")),
                    "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                    "_pubDt": pub_dt,
                    "sourceType": "x",
                    "sourceName": "X API (twitterapi.io)",
                    "channelId": "x_twitterapi_io",
                    "authorHandle": f"@{author}" if author else "",
                    "authorLabel": (tw.get("author") or {}).get("name") or "",
                    "defaultTopic": "",
                    "priorityBoost": 1.0,
                    "engagement": {
                        "likes": int(tw.get("likeCount") or 0),
                        "reposts": int(tw.get("retweetCount") or 0),
                        "replies": int(tw.get("replyCount") or 0),
                    },
                })
            return out, {
                "id": "x_twitterapi_io",
                "name": "X Live API (twitterapi.io)",
                "type": "x",
                "status": "ok",
                "fetched": len(out),
                "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        except Exception as exc:
            return [], {
                "id": "x_twitterapi_io",
                "name": "X Live API (twitterapi.io)",
                "type": "x",
                "status": "degraded",
                "fetched": 0,
                "error": str(exc)[:120],
                "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
            }

    if x_bearer:
        out = []
        q = "(from:elonmusk OR from:aleabitoreddit OR (AI robotics cybersecurity (NVDA OR TSLA))) -is:retweet"
        url = (
            "https://api.x.com/2/tweets/search/recent?"
            + urllib.parse.urlencode({
                "query": q,
                "max_results": 25,
                "tweet.fields": "created_at,public_metrics,author_id",
                "expansions": "author_id",
                "user.fields": "username,name",
            })
        )
        try:
            raw = _http_get_text(url, timeout=12.0, headers={"Authorization": f"Bearer {x_bearer}"})
            data = json.loads(raw)
            users = {u.get("id"): u for u in ((data.get("includes") or {}).get("users") or [])}
            for tw in (data.get("data") or []):
                txt = _strip_html(tw.get("text") or "")
                if len(txt) < 12:
                    continue
                u = users.get(tw.get("author_id"), {})
                uname = u.get("username") or ""
                pub_dt = _parse_pub_utc(tw.get("created_at"))
                pm = tw.get("public_metrics") or {}
                out.append({
                    "title": txt[:180],
                    "summary": txt[:320] if len(txt) > 180 else "",
                    "url": _safe_url(f"https://x.com/{uname}/status/{tw.get('id')}" if uname and tw.get("id") else ""),
                    "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                    "_pubDt": pub_dt,
                    "sourceType": "x",
                    "sourceName": "X API v2",
                    "channelId": "x_official_v2",
                    "authorHandle": f"@{uname}" if uname else "",
                    "authorLabel": u.get("name") or "",
                    "defaultTopic": "",
                    "priorityBoost": 1.0,
                    "engagement": {
                        "likes": int(pm.get("like_count") or 0),
                        "reposts": int(pm.get("retweet_count") or 0),
                        "replies": int(pm.get("reply_count") or 0),
                    },
                })
            return out, {
                "id": "x_official_v2",
                "name": "X Official API v2",
                "type": "x",
                "status": "ok",
                "fetched": len(out),
                "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        except Exception as exc:
            return [], {
                "id": "x_official_v2",
                "name": "X Official API v2",
                "type": "x",
                "status": "degraded",
                "fetched": 0,
                "error": str(exc)[:120],
                "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
            }

    return [], None


def _fetch_hackernews(min_points: int = 35) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    since_ts = int(time.time()) - 48 * 3600
    url = (
        "https://hn.algolia.com/api/v1/search?"
        + urllib.parse.urlencode({
            "tags": "story",
            "numericFilters": f"created_at_i>{since_ts},points>{min_points}",
            "hitsPerPage": 35,
        })
    )
    out: list[dict[str, Any]] = []
    try:
        data = json.loads(_http_get_text(url, timeout=10.0))
        for h in data.get("hits") or []:
            title = _strip_html(h.get("title") or "")
            if not title:
                continue
            pts = int(h.get("points") or 0)
            cmts = int(h.get("num_comments") or 0)
            oid = h.get("objectID") or ""
            link = _safe_url(h.get("url") or (f"https://news.ycombinator.com/item?id={oid}" if oid else ""))
            pub_dt = _parse_pub_utc(h.get("created_at_i") or h.get("created_at"))
            out.append({
                "title": title,
                "summary": f"HN 热度 {pts} pts · {cmts} 条评论 · 作者 {h.get('author') or '—'}",
                "url": link,
                "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                "_pubDt": pub_dt,
                "sourceType": "community",
                "sourceName": "Hacker News",
                "channelId": "hackernews",
                "authorHandle": "",
                "authorLabel": str(h.get("author") or ""),
                "defaultTopic": "",
                "priorityBoost": min(1.5, (pts / 250.0)),
                "engagement": {"points": pts, "comments": cmts},
            })
        return out, {
            "id": "hackernews",
            "name": "Hacker News",
            "type": "community",
            "status": "ok",
            "fetched": len(out),
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    except Exception as exc:
        return [], {
            "id": "hackernews",
            "name": "Hacker News",
            "type": "community",
            "status": "degraded",
            "fetched": 0,
            "error": str(exc)[:120],
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }


def _fetch_telegram_channel(channel: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    url = f"https://t.me/s/{urllib.parse.quote(channel)}"
    out: list[dict[str, Any]] = []
    try:
        page = _http_get_text(url, timeout=10.0)
        blocks = re.split(r'<div class="tgme_widget_message_wrap\b', page)[1:]
        for blk in blocks[-24:]:
            m_txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, flags=re.S)
            if not m_txt:
                continue
            body = _strip_html(m_txt.group(1))
            if len(body) < 18:
                continue
            m_time = re.search(r'datetime="([^"]+)"', blk)
            m_link = re.search(r'class="tgme_widget_message_date"[^>]*href="([^"]+)"', blk)
            pub_dt = _parse_pub_utc(m_time.group(1) if m_time else None)
            # First sentence as title
            first_line = re.split(r"[。！？\n]", body)[0].strip()
            title = (first_line if len(first_line) >= 14 else body)[:130]
            out.append({
                "title": title,
                "summary": body[:260] if len(body) > len(title) + 10 else "",
                "url": _safe_url(m_link.group(1) if m_link else url),
                "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                "_pubDt": pub_dt,
                "sourceType": "community",
                "sourceName": f"Telegram @{channel}",
                "channelId": f"tg_{channel}",
                "authorHandle": f"@{channel}",
                "authorLabel": f"TG/{channel}",
                "defaultTopic": "",
                "priorityBoost": 0.4,
                "engagement": {},
            })
        return out, {
            "id": f"tg_{channel}",
            "name": f"Telegram @{channel}",
            "type": "community",
            "status": "ok",
            "fetched": len(out),
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    except Exception as exc:
        return [], {
            "id": f"tg_{channel}",
            "name": f"Telegram @{channel}",
            "type": "community",
            "status": "degraded",
            "fetched": 0,
            "error": str(exc)[:120],
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }


def _fetch_rss_feed(feed_cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    fid = str(feed_cfg.get("id") or "rss")
    name = str(feed_cfg.get("name") or fid)
    url = str(feed_cfg.get("url") or "")
    topic = str(feed_cfg.get("topic") or "")
    out: list[dict[str, Any]] = []
    try:
        xml_txt = _http_get_text(url, timeout=10.0)
        for it in _parse_rss_xml(xml_txt)[:18]:
            title, _ = _clean_title(it.get("title", ""), name)
            if len(title) < 10:
                continue
            pub_dt = _parse_pub_utc(it.get("published"))
            summary = _strip_html(it.get("summary", ""))[:260]
            out.append({
                "title": title,
                "summary": summary,
                "url": _safe_url(it.get("url", "")),
                "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                "_pubDt": pub_dt,
                "sourceType": "news",
                "sourceName": name,
                "channelId": fid,
                "authorHandle": "",
                "authorLabel": name,
                "defaultTopic": topic,
                "priorityBoost": 0.4,
                "engagement": {},
            })
        return out, {
            "id": fid,
            "name": name,
            "type": "news",
            "status": "ok",
            "fetched": len(out),
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    except Exception as exc:
        return [], {
            "id": fid,
            "name": name,
            "type": "news",
            "status": "degraded",
            "fetched": 0,
            "error": str(exc)[:120],
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }


def _fetch_wallstreetcn_live() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.perf_counter()
    url = "https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=35"
    out: list[dict[str, Any]] = []
    try:
        data = json.loads(_http_get_text(url, timeout=9.0))
        for it in ((data.get("data") or {}).get("items") or []):
            content = _strip_html(it.get("content_text") or it.get("content") or "")
            title = _strip_html(it.get("title") or "")
            if not title and content:
                title = re.split(r"[。！？\n]", content)[0][:120]
            if len(title) < 10:
                continue
            pub_dt = _parse_pub_utc(it.get("display_time"))
            uri = _safe_url(it.get("uri") or "https://wallstreetcn.com/live/global")
            out.append({
                "title": title,
                "summary": content[:260] if content and content != title else "",
                "url": uri,
                "publishedUtc": pub_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if pub_dt else None,
                "_pubDt": pub_dt,
                "sourceType": "flash",
                "sourceName": "华尔街见闻 7×24",
                "channelId": "wscn_live",
                "authorHandle": "",
                "authorLabel": "华尔街见闻",
                "defaultTopic": "",
                "priorityBoost": 0.2,
                "engagement": {},
            })
        return out, {
            "id": "wscn_live",
            "name": "华尔街见闻 7×24",
            "type": "flash",
            "status": "ok",
            "fetched": len(out),
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    except Exception as exc:
        return [], {
            "id": "wscn_live",
            "name": "华尔街见闻 7×24",
            "type": "flash",
            "status": "degraded",
            "fetched": 0,
            "error": str(exc)[:120],
            "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        }


# ---------------------------------------------------------------------------
# Horizon-Style Scoring, Topic Tagging, Deduplication & 12h Briefing Rollup
# ---------------------------------------------------------------------------


def _match_topics(text_low: str, topics_cfg: list[dict[str, Any]], default_topic: str = "") -> list[str]:
    matched: list[str] = []
    for t in topics_cfg:
        tid = str(t.get("id") or "")
        if not tid:
            continue
        kws = t.get("keywords") or []
        hit = False
        for kw in kws:
            k = str(kw).strip().lower()
            if not k:
                continue
            if k.startswith("$"):
                if re.search(re.escape(k) + r"\b", text_low):
                    hit = True
                    break
            elif k.isascii() and len(k) <= 7 and " " not in k and "-" not in k:
                if re.search(r"\b" + re.escape(k) + r"\b", text_low):
                    hit = True
                    break
            else:
                if k in text_low:
                    hit = True
                    break
        if hit:
            matched.append(tid)
    if default_topic and default_topic not in matched:
        matched.insert(0, default_topic)
    return matched


def _score_item(
    raw: dict[str, Any],
    topics: list[str],
    tickers: list[str],
    now_utc: dt.datetime,
    window_hours: int,
) -> tuple[float, str, bool, float | None]:
    title = raw.get("title") or ""
    summary = raw.get("summary") or ""
    hay = f"{title} {summary}".lower()

    # Hard spam reject (cashtag stuffing / WhatsApp & Telegram signal scams)
    if any(n in hay for n in NOISE_TERMS):
        return 0.0, "NOISE", False, None
    cashtags = re.findall(r"\$[A-Z]{2,5}\b", title)
    if len(cashtags) >= 5 and len(title) < 160:
        return 0.0, "NOISE", False, None

    # Age & recency
    pub_dt: dt.datetime | None = raw.get("_pubDt")
    age_h: float | None = None
    in_12h = False
    recency_pts = 0.3
    if pub_dt is not None:
        age_h = max(0.0, (now_utc - pub_dt).total_seconds() / 3600.0)
        in_12h = age_h <= float(window_hours)
        if age_h <= 6.0:
            recency_pts = 2.0
        elif age_h <= 12.0:
            recency_pts = 1.7
        elif age_h <= 24.0:
            recency_pts = 1.2
        elif age_h <= 48.0:
            recency_pts = 0.7
        elif age_h <= 168.0:
            recency_pts = 0.4
        else:
            recency_pts = 0.1

    # Source credibility & X priority
    src_type = raw.get("sourceType") or "news"
    handle_low = (raw.get("authorHandle") or "").lower()
    if src_type == "x" and handle_low in ("@elonmusk", "@aleabitoreddit"):
        src_pts = 2.4
    elif src_type == "x":
        src_pts = 1.7
    elif src_type == "community":
        src_pts = 1.4
    elif src_type == "news":
        src_pts = 1.3
    else:
        src_pts = 1.1

    # Topic relevance & resonance
    topic_pts = min(1.8, 0.8 + (len(topics) - 1) * 0.45) if topics else 0.0
    if "baimao" in topics or "musk" in topics:
        topic_pts = min(2.0, topic_pts + 0.25)

    # Substance / signal terms + tickers
    sig_hits = sum(1 for kw in HIGH_SIGNAL_TERMS if kw in hay)
    substance_pts = min(1.5, sig_hits * 0.35) + min(0.6, len(tickers) * 0.25)

    # Priority boost from source (HN points, tracked KOL)
    boost = min(0.8, float(raw.get("priorityBoost") or 0.0) * 0.7)

    # Noise penalties
    penalty = 0.0
    if len(title) < 24:
        penalty += 1.4
    if title.startswith("@") and len(title) < 65 and not tickers:
        penalty += 2.0
    if not topics:
        penalty += 5.0

    score = max(0.0, min(9.8, 1.5 + recency_pts + src_pts + topic_pts + substance_pts + boost - penalty))
    score = round(score, 1)

    if score >= 8.5:
        tier = "GROUNDBREAKING"
    elif score >= 7.0:
        tier = "HIGH_SIGNAL"
    elif score >= 5.5:
        tier = "WATCH"
    else:
        tier = "NOISE"

    return score, tier, in_12h, (round(age_h, 1) if age_h is not None else None)


def _load_optional_ai_brief(path: Path = DEFAULT_AI_BRIEF_PATH) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not data.get("generatedAtUtc"):
            return None
        return data
    except Exception:
        return None


def _build_12h_brief(
    items: list[dict[str, Any]],
    topics_cfg: list[dict[str, Any]],
    now_utc: dt.datetime,
    ai_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now_bj = now_utc + dt.timedelta(hours=8)
    in12_items = [it for it in items if it.get("in12h")]
    x_items = [it for it in items if it.get("sourceType") == "x"]

    # Hot tickers frequency
    ticker_counts: dict[str, int] = {}
    for it in items:
        for tk in it.get("tickers") or []:
            ticker_counts[tk] = ticker_counts.get(tk, 0) + 1
    hot_tickers = [
        {"symbol": k, "mentions": v}
        for k, v in sorted(ticker_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]

    # Per-topic highlights
    sections: list[dict[str, Any]] = []
    md_lines: list[str] = [
        f"# Horizon 信息雷达 12小时情报简报 ({now_bj.strftime('%Y-%m-%d %H:%M')} UTC+8)",
        "",
        f"- 精选高信噪情报：**{len(items)}** 条（其中 12 小时内 **{len(in12_items)}** 条，X 平台直接动态 **{len(x_items)}** 条）",
        f"- 热门关联标的：{', '.join(t['symbol'] + '(' + str(t['mentions']) + ')' for t in hot_tickers[:6]) or '暂无'}",
        "",
    ]

    for t in topics_cfg:
        tid = str(t.get("id") or "")
        label = str(t.get("label") or tid)
        en = str(t.get("en") or "")
        t_items = [it for it in items if tid in (it.get("topics") or [])]
        t_12h = [it for it in t_items if it.get("in12h")]
        top_picks = t_items[:4]
        sections.append({
            "topicId": tid,
            "label": label,
            "en": en,
            "totalCount": len(t_items),
            "count12h": len(t_12h),
            "highlights": [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "score": p["score"],
                    "sourceType": p["sourceType"],
                    "sourceName": p["sourceName"],
                    "authorHandle": p.get("authorHandle") or "",
                    "lang": p["lang"],
                    "publishedUtc": p.get("publishedUtc"),
                    "in12h": p.get("in12h", False),
                    "url": p.get("url", ""),
                    "tickers": p.get("tickers") or [],
                }
                for p in top_picks
            ],
        })
        md_lines.append(f"## {label} ({en}) — {len(t_items)} 条")
        if not top_picks:
            md_lines.append("- 本窗口暂无高信噪新增动态。")
        else:
            for p in top_picks[:3]:
                who = f" {p['authorHandle']}" if p.get("authorHandle") else ""
                lnk = f" ({p['url']})" if p.get("url") else ""
                md_lines.append(f"- **[{p['score']}]** [{p['sourceName']}{who}] {p['title']}{lnk}")
        md_lines.append("")

    # Next 12h scheduled slot (08:00 / 20:00 Asia/Shanghai)
    if now_bj.hour < 8:
        nxt_bj = now_bj.replace(hour=8, minute=0, second=0, microsecond=0)
    elif now_bj.hour < 20:
        nxt_bj = now_bj.replace(hour=20, minute=0, second=0, microsecond=0)
    else:
        nxt_bj = (now_bj + dt.timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)

    return {
        "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtLocal": now_bj.strftime("%Y-%m-%d %H:%M UTC+8"),
        "nextScheduledLocal": nxt_bj.strftime("%Y-%m-%d %H:%M UTC+8"),
        "cadenceHours": 12,
        "totalItems": len(items),
        "count12h": len(in12_items),
        "xCount": len(x_items),
        "zhCount": sum(1 for it in items if it.get("lang") == "zh"),
        "enCount": sum(1 for it in items if it.get("lang") == "en"),
        "hotTickers": hot_tickers,
        "sections": sections,
        "markdown": "\n".join(md_lines).strip(),
        "aiCuratedBrief": ai_brief,
    }


def load_radar_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_RADAR_CONFIG))


def fetch_radar(
    config: dict[str, Any] | None = None,
    allow_cache: bool = True,
    cache_path: Path = DEFAULT_CACHE_PATH,
    ai_brief_path: Path = DEFAULT_AI_BRIEF_PATH,
) -> dict[str, Any]:
    """
    Fetch, score, deduplicate, and package Horizon-inspired X & bilingual tech/stock radar.
    Pure Python stdlib, safe fallback to disk cache if network fails.
    """
    t0 = time.perf_counter()
    cfg = config if isinstance(config, dict) else load_radar_config()
    now_utc = dt.datetime.now(dt.timezone.utc)
    ttl = int(cfg.get("cacheTtlSeconds") or 1800)

    # Check fresh cache
    if allow_cache and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            gen = _parse_pub_utc(cached.get("generatedAtUtc"))
            if gen is not None and (now_utc - gen).total_seconds() <= ttl:
                # Re-attach latest AI curated brief even when serving cached feed
                ai_b = _load_optional_ai_brief(ai_brief_path)
                if isinstance(cached.get("brief12h"), dict):
                    cached["brief12h"]["aiCuratedBrief"] = ai_b
                cached["fromCache"] = True
                return cached
        except Exception:
            pass

    if cfg.get("enabled") is False:
        return {
            "schemaVersion": "2.2",
            "enabled": False,
            "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "fromCache": False,
            "isStale": False,
            "items": [],
            "topics": cfg.get("topics") or [],
            "trackedXAccounts": cfg.get("trackedXAccounts") or [],
            "brief12h": _build_12h_brief([], cfg.get("topics") or [], now_utc, _load_optional_ai_brief(ai_brief_path)),
            "sourceHealth": [],
            "xProviderMode": "disabled",
        }

    src_cfg = cfg.get("sources") or {}
    topics_cfg = cfg.get("topics") or DEFAULT_RADAR_CONFIG["topics"]
    window_hours = int(cfg.get("windowHours") or 12)
    max_items = int(cfg.get("maxItems") or 72)
    min_score = float(cfg.get("minScore") or 5.2)

    tasks: list[tuple[str, Any, tuple[Any, ...]]] = []

    # 1. X (Twitter) Direct Index (Zero-Key live X posts via Google News site:x.com)
    if (src_cfg.get("xDirectIndex") or {}).get("enabled", True):
        # VIP KOL timelines (@elonmusk & @aleabitoreddit 白毛股神)
        tasks.append((
            "x_elonmusk", _fetch_gnews_query,
            ("x_elonmusk", "site:x.com/elonmusk when:3d", "en-US", "US", "US:en", "x", "X @elonmusk", "musk", "@elonmusk", "Elon Musk (马斯克)", 1.0, 14),
        ))
        tasks.append((
            "x_aleabitoreddit", _fetch_gnews_query,
            ("x_aleabitoreddit", "site:x.com/aleabitoreddit when:14d", "en-US", "US", "US:en", "x", "X @aleabitoreddit (白毛股神)", "baimao", "@aleabitoreddit", "白毛股神 Serenity", 1.2, 14),
        ))
        # X topic streams (EN + ZH)
        tasks.append((
            "x_ai_en", _fetch_gnews_query,
            ("x_ai_en", 'site:x.com (OpenAI OR Anthropic OR Claude OR Grok OR NVIDIA OR "AI agent" OR LLM) when:24h', "en-US", "US", "US:en", "x", "X · AI 英文热议", "ai", "", "", 0.5, 16),
        ))
        tasks.append((
            "x_robotics_en", _fetch_gnews_query,
            ("x_robotics_en", "site:x.com (Optimus OR humanoid OR robotics OR Unitree OR Figure) when:48h", "en-US", "US", "US:en", "x", "X · 机器人热议", "robotics", "", "", 0.6, 14),
        ))
        tasks.append((
            "x_cyber_en", _fetch_gnews_query,
            ("x_cyber_en", 'site:x.com (cybersecurity OR "zero-day" OR CVE OR ransomware OR CrowdStrike OR PaloAlto) when:48h', "en-US", "US", "US:en", "x", "X · 网络安全热议", "cybersecurity", "", "", 0.6, 14),
        ))
        tasks.append((
            "x_markets_en", _fetch_gnews_query,
            ("x_markets_en", 'site:x.com ("$NVDA" OR "$TSLA" OR "$AVGO" OR "$CRWD" OR "$PLTR" OR "AI stocks") when:24h', "en-US", "US", "US:en", "x", "X · 美股科技热议", "hot_markets", "", "", 0.5, 14),
        ))
        tasks.append((
            "x_zh_ai_robot", _fetch_gnews_query,
            ("x_zh_ai_robot", "site:x.com (人工智能 OR 大模型 OR 人形机器人 OR 具身智能 OR 宇树 OR Optimus OR 马斯克) when:48h", "zh-CN", "CN", "CN:zh-Hans", "x", "X · 中文 AI 与机器人", "", "", "", 0.85, 16),
        ))
        tasks.append((
            "x_zh_stock_cyber", _fetch_gnews_query,
            ("x_zh_stock_cyber", "site:x.com (美股 OR A股 OR 港股 OR 英伟达 OR 特斯拉 OR 白毛股神 OR 光模块 OR 网络安全) when:48h", "zh-CN", "CN", "CN:zh-Hans", "x", "X · 中文股市与网安", "", "", "", 0.85, 16),
        ))

    # 2. Bilingual Deep Coverage (Google News EN + ZH)
    if (src_cfg.get("googleNewsBilingual") or {}).get("enabled", True):
        tasks.append((
            "gnews_baimao_zh", _fetch_gnews_query,
            ("gnews_baimao_zh", '("白毛股神" OR "aleabitoreddit" OR "Serenity" 磷化铟 OR 光模块) when:14d', "zh-CN", "CN", "CN:zh-Hans", "news", "中文深度 · 白毛股神追踪", "baimao", "@aleabitoreddit", "白毛股神 Serenity", 0.9, 10),
        ))
        tasks.append((
            "gnews_zh_tech", _fetch_gnews_query,
            ("gnews_zh_tech", "(人工智能 OR 人形机器人 OR 网络安全 OR 马斯克) (美股 OR A股 OR 港股 OR 科技) when:24h", "zh-CN", "CN", "CN:zh-Hans", "news", "中文财经科技热榜", "", "", "", 0.4, 14),
        ))
        tasks.append((
            "gnews_en_kol", _fetch_gnews_query,
            ("gnews_en_kol", '("Elon Musk" OR "Sam Altman" OR "Jensen Huang" OR "CrowdStrike" OR "Optimus") (AI OR robotics OR cybersecurity OR stock) when:24h', "en-US", "US", "US:en", "news", "英文科技股市焦点", "", "", "", 0.4, 14),
        ))

    # 3. Hacker News
    if (src_cfg.get("hackerNews") or {}).get("enabled", True):
        min_pts = int((src_cfg.get("hackerNews") or {}).get("minPoints") or 35)
        tasks.append(("hackernews", _fetch_hackernews, (min_pts,)))

    # 4. Telegram public tech/X relay (Horizon built-in default channel)
    if (src_cfg.get("telegram") or {}).get("enabled", True):
        for ch in (src_cfg.get("telegram") or {}).get("channels") or ["zaihuapd"]:
            tasks.append((f"tg_{ch}", _fetch_telegram_channel, (str(ch),)))

    # 5. Specialized Tech / Cyber / CN AI RSS Feeds
    for feed_cfg in src_cfg.get("rss") or []:
        if isinstance(feed_cfg, dict) and feed_cfg.get("enabled", True) and feed_cfg.get("url"):
            tasks.append((str(feed_cfg.get("id") or "rss"), _fetch_rss_feed, (feed_cfg,)))

    # 6. WallstreetCN 7x24 Global Financial Flash
    if (src_cfg.get("wallstreetcnLive") or {}).get("enabled", True):
        tasks.append(("wscn_live", _fetch_wallstreetcn_live, ()))

    raw_items: list[dict[str, Any]] = []
    source_health: list[dict[str, Any]] = []

    # Optional paid X API hook (only runs if env var is set)
    x_provider_mode = "zero_key_x_index"
    if os.environ.get("TWITTERAPI_IO_KEY", "").strip():
        x_provider_mode = "twitterapi_io+x_index"
    elif os.environ.get("X_BEARER_TOKEN", "").strip():
        x_provider_mode = "x_api_v2+x_index"

    opt_items, opt_health = _fetch_optional_x_api(cfg)
    if opt_health is not None:
        raw_items.extend(opt_items)
        source_health.append(opt_health)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(fn, *fargs) for _, fn, fargs in tasks]
        for fut in concurrent.futures.as_completed(futs):
            try:
                its, hlth = fut.result()
                raw_items.extend(its)
                source_health.append(hlth)
            except Exception as exc:
                source_health.append({"id": "worker", "name": "worker", "type": "unknown", "status": "degraded", "fetched": 0, "error": str(exc)[:100]})

    # If everything failed live and stale cache exists, serve stale cache gracefully
    ok_sources = sum(1 for h in source_health if h.get("status") == "ok" and int(h.get("fetched") or 0) > 0)
    if not raw_items and cache_path.exists():
        try:
            stale = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            stale["fromCache"] = True
            stale["isStale"] = True
            stale["sourceHealth"] = source_health
            return stale
        except Exception:
            pass

    # Score, tag, and enrich every raw item
    scored: list[dict[str, Any]] = []
    for raw in raw_items:
        title = raw.get("title") or ""
        summary = raw.get("summary") or ""
        comb = f"{title} {summary} {raw.get('authorHandle') or ''} {raw.get('authorLabel') or ''}"
        comb_low = comb.lower()

        topics = _match_topics(comb_low, topics_cfg, default_topic=raw.get("defaultTopic") or "")
        tickers = _extract_tickers(comb)
        handles = _extract_handles(comb)
        author_h = raw.get("authorHandle") or (handles[0] if (raw.get("sourceType") == "x" and handles) else "")
        lang = _detect_lang(f"{title} {summary}")

        score, tier, in_12h, age_h = _score_item(raw, topics, tickers, now_utc, window_hours)
        if score < min_score or not topics:
            continue

        uid = hashlib.sha1(f"{raw.get('url') or ''}|{title[:80]}".encode("utf-8", "ignore")).hexdigest()[:12]
        scored.append({
            "id": f"rad_{uid}",
            "title": title,
            "summary": summary,
            "url": raw.get("url") or "",
            "publishedUtc": raw.get("publishedUtc"),
            "ageHours": age_h,
            "in12h": in_12h,
            "lang": lang,
            "sourceType": raw.get("sourceType") or "news",
            "sourceName": raw.get("sourceName") or "Web",
            "channelId": raw.get("channelId") or "",
            "authorHandle": author_h,
            "authorLabel": raw.get("authorLabel") or "",
            "topics": topics,
            "primaryTopic": topics[0],
            "tickers": tickers,
            "score": score,
            "tier": tier,
            "engagement": raw.get("engagement") or {},
            "_tokens": _norm_tokens(title),
        })

    # Sort by score DESC, then recency DESC
    scored.sort(key=lambda x: (-x["score"], x["ageHours"] if x["ageHours"] is not None else 9999.0))

    # Near-duplicate suppression (Horizon Topic Dedup)
    deduped: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for it in scored:
        u = it["url"]
        if u and u in seen_urls:
            continue
        is_dup = False
        for kept in deduped:
            if _jaccard(it["_tokens"], kept["_tokens"]) >= 0.62:
                is_dup = True
                break
        if is_dup:
            continue
        if u:
            seen_urls.add(u)
        deduped.append(it)

    # Balanced Digest Selection across all 6 topics + Bilingual ZH/EN guarantee
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    # Pass 1: guarantee up to 7 top items per topic (preferring topic-primary matches)
    for t in topics_cfg:
        tid = str(t.get("id") or "")
        cnt = 0
        for it in deduped:
            if it["id"] in selected_ids:
                continue
            if tid in it["topics"]:
                selected.append(it)
                selected_ids.add(it["id"])
                cnt += 1
                if cnt >= 7:
                    break
    # Pass 2: guarantee at least 24 Chinese items (bilingual balance)
    zh_now = sum(1 for it in selected if it["lang"] == "zh")
    for it in deduped:
        if zh_now >= 24 or len(selected) >= max_items:
            break
        if it["lang"] == "zh" and it["id"] not in selected_ids:
            selected.append(it)
            selected_ids.add(it["id"])
            zh_now += 1
    # Pass 3: fill remaining slots up to max_items by global score
    for it in deduped:
        if len(selected) >= max_items:
            break
        if it["id"] not in selected_ids:
            selected.append(it)
            selected_ids.add(it["id"])

    # Clean internal token set & final sort (12h high-signal & VIP first, then score)
    for it in selected:
        it.pop("_tokens", None)
    selected.sort(key=lambda x: (-(1 if x["in12h"] else 0) * 0.6 - x["score"], x["ageHours"] if x["ageHours"] is not None else 9999.0))

    ai_brief = _load_optional_ai_brief(ai_brief_path)
    brief12h = _build_12h_brief(selected, topics_cfg, now_utc, ai_brief=ai_brief)
    source_health.sort(key=lambda h: (0 if h.get("type") == "x" else 1, str(h.get("id") or "")))

    result = {
        "schemaVersion": "2.2",
        "enabled": True,
        "inspiredBy": "Thysrael/Horizon",
        "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtLocal": (now_utc + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M UTC+8"),
        "elapsedMs": round((time.perf_counter() - t0) * 1000.0, 1),
        "fromCache": False,
        "isStale": ok_sources == 0,
        "xProviderMode": x_provider_mode,
        "windowHours": window_hours,
        "topics": [{"id": t["id"], "label": t["label"], "en": t.get("en", "")} for t in topics_cfg],
        "trackedXAccounts": cfg.get("trackedXAccounts") or [],
        "brief12h": brief12h,
        "items": selected,
        "sourceHealth": source_health,
    }

    # Atomic write disk cache
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_name(f"{cache_path.name}.tmp.{os.getpid()}")
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, cache_path)
    except Exception:
        pass

    return result


def generate_mock_radar(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministic offline Horizon radar payload for --mock / QA Gate tests."""
    cfg = config if isinstance(config, dict) else load_radar_config()
    now_utc = dt.datetime.now(dt.timezone.utc)
    topics_cfg = cfg.get("topics") or DEFAULT_RADAR_CONFIG["topics"]
    mock_items = [
        {
            "id": "rad_mock_01",
            "title": "Elon Musk: Grok 5 training update & Optimus Gen 3 autonomous demo on X",
            "summary": "马斯克在 X 披露 Grok 5 训练进展与 Optimus Gen 3 无遥操自主演示，引发美股 AI 与机器人产业链热议。",
            "url": "https://x.com/elonmusk",
            "publishedUtc": (now_utc - dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ageHours": 2.0,
            "in12h": True,
            "lang": "en",
            "sourceType": "x",
            "sourceName": "X (Twitter)",
            "channelId": "x_elonmusk",
            "authorHandle": "@elonmusk",
            "authorLabel": "Elon Musk (马斯克)",
            "topics": ["musk", "ai", "robotics"],
            "primaryTopic": "musk",
            "tickers": ["US:TSLA", "US:NVDA"],
            "score": 9.4,
            "tier": "GROUNDBREAKING",
            "engagement": {},
        },
        {
            "id": "rad_mock_02",
            "title": "白毛股神 Serenity (@aleabitoreddit): 光通信 InP 衬底与激光器短缺链条深度复盘",
            "summary": "解析光通信 100mW 以上激光器与磷化铟衬底产能瓶颈，提及 $AXTI、$SIVE、$COHR 等核心供应链标的。",
            "url": "https://x.com/aleabitoreddit",
            "publishedUtc": (now_utc - dt.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ageHours": 5.0,
            "in12h": True,
            "lang": "zh",
            "sourceType": "x",
            "sourceName": "X (Twitter)",
            "channelId": "x_aleabitoreddit",
            "authorHandle": "@aleabitoreddit",
            "authorLabel": "白毛股神 Serenity",
            "topics": ["baimao", "ai", "hot_markets"],
            "primaryTopic": "baimao",
            "tickers": ["US:AXTI", "US:SIVE", "US:NVDA"],
            "score": 9.1,
            "tier": "GROUNDBREAKING",
            "engagement": {},
        },
        {
            "id": "rad_mock_03",
            "title": "AI-driven zero-day defense & CrowdStrike / Palo Alto enterprise cybersecurity demand",
            "summary": "网络安全板块受 AI 自动化漏洞挖掘与防御升级催化，美股网安龙头估值与订单成为 X 英文热议焦点。",
            "url": "https://thehackernews.com/",
            "publishedUtc": (now_utc - dt.timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ageHours": 6.0,
            "in12h": True,
            "lang": "en",
            "sourceType": "news",
            "sourceName": "The Hacker News",
            "channelId": "thn_cyber",
            "authorHandle": "",
            "authorLabel": "The Hacker News",
            "topics": ["cybersecurity", "ai", "hot_markets"],
            "primaryTopic": "cybersecurity",
            "tickers": ["US:CRWD", "US:PANW", "US:NET"],
            "score": 8.2,
            "tier": "HIGH_SIGNAL",
            "engagement": {},
        },
    ]
    return {
        "schemaVersion": "2.2",
        "enabled": True,
        "inspiredBy": "Thysrael/Horizon",
        "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generatedAtLocal": (now_utc + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M UTC+8"),
        "elapsedMs": 1.0,
        "fromCache": False,
        "isStale": False,
        "xProviderMode": "mock",
        "windowHours": 12,
        "topics": [{"id": t["id"], "label": t["label"], "en": t.get("en", "")} for t in topics_cfg],
        "trackedXAccounts": cfg.get("trackedXAccounts") or [],
        "brief12h": _build_12h_brief(mock_items, topics_cfg, now_utc, None),
        "items": mock_items,
        "sourceHealth": [{"id": "mock_radar", "name": "Mock Horizon Radar", "type": "x", "status": "ok", "fetched": 3, "elapsedMs": 1.0}],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Horizon-Inspired X & Bilingual Tech/Stock Radar")
    parser.add_argument("--no-cache", action="store_true", help="Bypass 30-min local cache and fetch fresh feeds")
    parser.add_argument("--mock", action="store_true", help="Output deterministic mock radar JSON")
    parser.add_argument("--markdown", action="store_true", help="Print 12-hour Markdown briefing to stdout")
    parser.add_argument("--out-md", type=str, default="", help="Write 12-hour Markdown briefing to file path")
    args = parser.parse_args(argv)

    data = generate_mock_radar() if args.mock else fetch_radar(allow_cache=not args.no_cache)
    md = (data.get("brief12h") or {}).get("markdown") or ""
    if args.out_md:
        p = Path(args.out_md)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md + "\n", encoding="utf-8")
    if args.markdown:
        print(md)
    else:
        b = data.get("brief12h") or {}
        print(
            f"[radar_layer] OK items={b.get('totalItems', 0)} (12h={b.get('count12h', 0)}, "
            f"X={b.get('xCount', 0)}, ZH={b.get('zhCount', 0)}, EN={b.get('enCount', 0)}) "
            f"elapsed={data.get('elapsedMs', 0)}ms sources_ok="
            f"{sum(1 for s in data.get('sourceHealth', []) if s.get('status') == 'ok')}/{len(data.get('sourceHealth', []))}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
