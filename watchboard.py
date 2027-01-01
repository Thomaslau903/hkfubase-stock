#!/usr/bin/env python3
"""
A/HK/US Three-Market Quant Research Watchboard v2 — Orchestrator & Dual-Mode Host
Owner: APPLE (Agent C · Product, UI & Packaging)
Runtime: Python 3.11+ standard library only (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import hmac
import http.cookies
import http.server
import json
import math
import os
import re
import secrets
import shutil
import socketserver
import sys
import threading
import time
import urllib.parse
import webbrowser
import zipfile
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_DIR = BASE_DIR / "config"
DEFAULT_STATE_DIR = BASE_DIR / "state"
DEFAULT_OUTPUT_DIR = BASE_DIR / "output"
DEFAULT_DIST_DIR = BASE_DIR / "dist"
DEFAULT_SITE_DIR = BASE_DIR / "site"
UI_DIR = BASE_DIR / "ui"

DEFAULT_BENCHMARKS = [
    "IDX:SH000300",
    "IDX:HKHSI",
    "IDX:HKHSTECH",
    "IDX:USSPX",
    "IDX:USNDX",
]

CSS_FILES = [
    "css/01_tokens.css",
    "css/02_layout.css",
    "css/03_components.css",
]

JS_FILES = [
    "js/01_utils.js",
    "js/02_adapter.js",
    "js/03_state.js",
    "js/04_clock.js",
    "js/05_indicators_lite.js",
    "js/06_charts.js",
    "js/07_dca.js",
    "js/views/v1_watchlist.js",
    "js/views/v2_portfolio.js",
    "js/views/v3_technicals.js",
    "js/views/v4_fundamentals.js",
    "js/views/v5_factors.js",
    "js/views/v6_dca.js",
    "js/views/v7_announcements.js",
    "js/views/v8_alerts.js",
    "js/views/v9_radar.js",
    "js/views/drawer_detail.js",
    "js/99_app.js",
]

PACKAGE_EXCLUDED_DIRS = {
    "cache",
    "state",
    "output",
    "dist",
    "site",
    "reports",
    "__pycache__",
    ".git",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
}

PACKAGE_EXCLUDED_RELPATHS = {
    "config/portfolio.json",
    "acceptance_report.md",
}

PACKAGE_EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".tmp")

MAX_STATIC_HTML_BYTES = 2 * 1024 * 1024  # 2 MB hard budget


# ---------------------------------------------------------------------------
# 1. Safe JSON, Atomic File I/O, Canonical Symbol & v1 -> v2 Migration
# ---------------------------------------------------------------------------


def sanitize_json_values(obj: Any) -> Any:
    """Recursively convert NaN/Infinity to None per frozen contract null iron law."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {str(k): sanitize_json_values(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json_values(v) for v in obj]
    return obj


def safe_json_for_html(obj: Any) -> str:
    """Serialize JSON safely for inline <script type='application/json'> with Unicode escaping."""
    clean = sanitize_json_values(obj)
    raw = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def read_json_file(path: Path) -> Any:
    """Read JSON using utf-8-sig to remain compatible with Windows Notepad UTF-8 BOM."""
    with path.open("r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def atomic_write_json(path: Path, data: Any, keep_backups: int = 5) -> None:
    """Atomically write JSON with optional rotating .bak1..bakN backups."""
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = sanitize_json_values(data)
    text = json.dumps(clean, ensure_ascii=False, indent=2, allow_nan=False) + "\n"

    if keep_backups > 0 and path.exists():
        for idx in range(keep_backups, 1, -1):
            older = path.with_name(f"{path.name}.bak{idx - 1}")
            newer = path.with_name(f"{path.name}.bak{idx}")
            if older.exists():
                try:
                    os.replace(older, newer)
                except OSError:
                    shutil.copy2(older, newer)
        bak1 = path.with_name(f"{path.name}.bak1")
        shutil.copy2(path, bak1)

    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def normalize_symbol(raw: str) -> str:
    """Normalize v1/user aliases into Canonical Symbol {EXCHANGE}:{CODE}."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if s == "*":
        return "*"

    up = s.upper()
    if up.startswith("IDX:"):
        code = up[4:].replace("_", "")
        return f"IDX:{code}"

    # Already canonical
    m_can = re.match(r"^(SH|SZ|BJ|HK|US):([A-Z0-9.\-]+)$", up)
    if m_can:
        exch, code = m_can.group(1), m_can.group(2)
        if exch == "HK" and code.isdigit():
            code = code.zfill(5)
        return f"{exch}:{code}"

    # Suffix format: 600519.SH / 600519.SS / 0700.HK / AAPL.US
    m_suf = re.match(r"^([A-Z0-9.\-]+)\.(SH|SS|SZ|BJ|HK|US)$", up)
    if m_suf:
        code, exch = m_suf.group(1), m_suf.group(2)
        if exch == "SS":
            exch = "SH"
        if exch == "HK" and code.isdigit():
            code = code.zfill(5)
        return f"{exch}:{code}"

    # Prefix format without colon: sh600519 / hk700 / usAAPL
    m_pre = re.match(r"^(SH|SZ|BJ)(\d{6})$", up)
    if m_pre:
        return f"{m_pre.group(1)}:{m_pre.group(2)}"
    m_hk = re.match(r"^HK(\d{1,5})$", up)
    if m_hk:
        return f"HK:{m_hk.group(1).zfill(5)}"
    m_us = re.match(r"^US([A-Z][A-Z0-9.\-]*)$", up)
    if m_us:
        return f"US:{m_us.group(1)}"

    # Bare 6-digit CN code
    if re.match(r"^\d{6}$", up):
        if up.startswith(("6", "5", "9")):
            if up.startswith("92"):
                return f"BJ:{up}"
            return f"SH:{up}"
        if up.startswith(("4", "8")):
            return f"BJ:{up}"
        return f"SZ:{up}"

    # Bare 4-5 digit HK code
    if re.match(r"^\d{4,5}$", up):
        return f"HK:{up.zfill(5)}"

    # Bare US ticker
    if re.match(r"^[A-Z][A-Z0-9.\-]{0,9}$", up):
        return f"US:{up}"

    return up


def infer_market_from_symbol(sym: str) -> str:
    if sym.startswith(("SH:", "SZ:", "BJ:")):
        return "CN"
    if sym.startswith("HK:"):
        return "HK"
    if sym.startswith("US:"):
        return "US"
    if sym.startswith("IDX:SH") or sym.startswith("IDX:SZ"):
        return "CN"
    if sym.startswith("IDX:HK"):
        return "HK"
    return "US"


def infer_currency_from_symbol(sym: str) -> str:
    mkt = infer_market_from_symbol(sym)
    if mkt == "CN":
        return "CNY"
    if mkt == "HK":
        return "HKD"
    return "USD"


def default_watchlist() -> dict[str, Any]:
    return {
        "schemaVersion": 2,
        "groups": ["核心蓝筹", "港股科技", "美股核心", "全球ETF"],
        "benchmarks": list(DEFAULT_BENCHMARKS),
        "items": [
            {"symbol": "SH:600519", "name": "贵州茅台", "group": "核心蓝筹", "assetType": "EQUITY", "tags": ["消费龙头"], "note": ""},
            {"symbol": "SZ:300750", "name": "宁德时代", "group": "核心蓝筹", "assetType": "EQUITY", "tags": ["新能源"], "note": ""},
            {"symbol": "SH:510300", "name": "沪深300ETF", "group": "全球ETF", "assetType": "ETF", "tags": ["宽基ETF"], "note": ""},
            {"symbol": "HK:00700", "name": "腾讯控股", "group": "港股科技", "assetType": "EQUITY", "tags": ["互联网"], "note": ""},
            {"symbol": "HK:09988", "name": "阿里巴巴-W", "group": "港股科技", "assetType": "EQUITY", "tags": ["电商"], "note": ""},
            {"symbol": "HK:02800", "name": "盈富基金", "group": "全球ETF", "assetType": "ETF", "tags": ["恒指ETF"], "note": ""},
            {"symbol": "US:AAPL", "name": "Apple Inc.", "group": "美股核心", "assetType": "EQUITY", "tags": ["科技"], "note": ""},
            {"symbol": "US:NVDA", "name": "NVIDIA Corp.", "group": "美股核心", "assetType": "EQUITY", "tags": ["AI算力"], "note": ""},
            {"symbol": "US:BABA", "name": "Alibaba ADR", "group": "港股科技", "assetType": "ADR", "tags": ["ADR"], "note": ""},
            {"symbol": "US:QQQ", "name": "Invesco QQQ", "group": "全球ETF", "assetType": "ETF", "tags": ["纳指100"], "note": ""},
            {"symbol": "US:SPY", "name": "SPDR S&P 500", "group": "全球ETF", "assetType": "ETF", "tags": ["标普500"], "note": ""},
            {"symbol": "US:BRK.B", "name": "Berkshire Hathaway B", "group": "美股核心", "assetType": "EQUITY", "tags": ["价值"], "note": ""},
        ],
        "dcaDefaults": {
            "defaultSymbol": "SH:510300",
            "candidates": ["SH:510300", "HK:02800", "US:QQQ", "US:SPY"],
            "amount": 2000,
            "frequency": "monthly",
            "years": 5,
            "feeRate": 0.001,
            "strategy": "ma_deviation",
        },
    }


def default_portfolio(base_ccy: str = "CNY") -> dict[str, Any]:
    return {
        "schemaVersion": 2,
        "baseCurrency": base_ccy,
        "cash": {"CNY": 0.0, "HKD": 0.0, "USD": 0.0},
        "positions": [],
        "transactions": [],
    }


def default_alerts() -> dict[str, Any]:
    return {
        "schemaVersion": 2,
        "globalCooldownMinutes": 60,
        "desktopNotify": True,
        "soundAlert": False,
        "rules": [],
    }


def default_settings() -> dict[str, Any]:
    return {
        "schemaVersion": 2,
        "data": {
            "secUserAgentEmail": "research@local.invalid",
            "klineYears": 5,
            "dcaKlineYears": 10,
            "timeoutSec": 10,
            "maxWorkers": 6,
        },
        "bollProfile": "population",
        "factorWeights": {
            "value": 20,
            "quality": 25,
            "growth": 20,
            "momentum": 15,
            "lowVol": 10,
            "priceVol": 10,
        },
        "riskThresholds": {
            "maxSingleWeightPct": 25.0,
            "maxMarketWeightPct": 60.0,
            "maxSectorWeightPct": 40.0,
            "hhiWarning": 2500,
        },
        "theme": "light",
        "colorConvention": "market_adaptive",
        "displayCurrency": "NATIVE",
        "baseCurrency": "CNY",
        "privacyMode": False,
        "pollIntervalSec": 30,
        "serverPort": 8765,
        "autoOpenBrowser": True,
    }


def migrate_v1_dict_to_v2(v1: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Losslessly convert a v1 flat watchboard config dict into 4 v2 config dicts."""
    wl = default_watchlist()
    pf = default_portfolio(str(v1.get("baseCurrency") or "CNY").upper())
    al = default_alerts()
    st = default_settings()

    raw_items = v1.get("items") or v1.get("stocks") or v1.get("watchlist") or v1.get("codes") or []
    items_v2: list[dict[str, Any]] = []
    seen_groups: list[str] = list(v1.get("groups") or [])
    for entry in raw_items:
        if isinstance(entry, str):
            sym = normalize_symbol(entry)
            if sym:
                items_v2.append({"symbol": sym, "name": sym, "group": "默认分组", "assetType": "EQUITY", "tags": [], "note": ""})
        elif isinstance(entry, dict):
            raw_code = entry.get("symbol") or entry.get("code") or ""
            sym = normalize_symbol(str(raw_code))
            if not sym:
                continue
            grp = str(entry.get("group") or "默认分组")
            if grp and grp not in seen_groups:
                seen_groups.append(grp)
            at = str(entry.get("assetType") or "EQUITY").upper()
            if at == "STOCK":
                at = "EQUITY"
            items_v2.append({
                "symbol": sym,
                "name": str(entry.get("name") or sym),
                "group": grp,
                "assetType": at,
                "tags": list(entry.get("tags") or []),
                "note": str(entry.get("note") or ""),
            })
            # Losslessly migrate inline v1 holding fields if present on watchlist row
            shares = entry.get("shares") or entry.get("qty") or entry.get("quantity")
            if isinstance(shares, (int, float)) and shares > 0:
                pf["positions"].append({
                    "symbol": sym,
                    "shares": float(shares),
                    "avgCost": float(entry.get("avgCost") or entry.get("cost") or 0.0),
                    "currency": str(entry.get("currency") or infer_currency_from_symbol(sym)).upper(),
                    "account": str(entry.get("account") or "v1迁移账户"),
                    "note": str(entry.get("note") or ""),
                })
    if items_v2:
        wl["items"] = items_v2
    if seen_groups:
        wl["groups"] = seen_groups

    # Top-level v1 portfolio / holdings
    raw_pos = v1.get("positions") or v1.get("holdings") or []
    if isinstance(raw_pos, list):
        existing_syms = {p["symbol"] for p in pf["positions"]}
        for pos in raw_pos:
            if not isinstance(pos, dict):
                continue
            sym = normalize_symbol(str(pos.get("symbol") or pos.get("code") or ""))
            if not sym or sym in existing_syms:
                continue
            pf["positions"].append({
                "symbol": sym,
                "shares": float(pos.get("shares") or pos.get("qty") or 0.0),
                "avgCost": float(pos.get("avgCost") or pos.get("cost") or 0.0),
                "currency": str(pos.get("currency") or infer_currency_from_symbol(sym)).upper(),
                "account": str(pos.get("account") or "v1迁移账户"),
                "note": str(pos.get("note") or ""),
            })
            existing_syms.add(sym)
    if isinstance(v1.get("cash"), dict):
        pf["cash"].update({str(k).upper(): float(v) for k, v in v1["cash"].items() if isinstance(v, (int, float))})

    # v1 alerts
    raw_alerts = v1.get("alerts") or v1.get("rules") or []
    if isinstance(raw_alerts, list):
        for idx, r in enumerate(raw_alerts):
            if not isinstance(r, dict):
                continue
            sym = normalize_symbol(str(r.get("symbol") or r.get("code") or "*"))
            al["rules"].append({
                "id": str(r.get("id") or f"v1_alrt_{idx + 1:03d}"),
                "enabled": bool(r.get("enabled", True)),
                "symbol": sym,
                "category": str(r.get("category") or "price"),
                "ruleType": str(r.get("ruleType") or r.get("type") or "price_gte"),
                "params": dict(r.get("params") or ({"threshold": r["threshold"]} if "threshold" in r else {})),
                "triggerMode": str(r.get("triggerMode") or "edge"),
                "cooldownMinutes": float(r.get("cooldownMinutes") or 60),
                "hysteresisPct": float(r.get("hysteresisPct") or 0.2),
                "note": str(r.get("note") or ""),
            })

    # v1 settings keys
    for key in ("theme", "colorConvention", "displayCurrency", "baseCurrency", "bollProfile", "privacyMode", "pollIntervalSec", "serverPort", "autoOpenBrowser"):
        if key in v1:
            st[key] = v1[key]
    if isinstance(v1.get("factorWeights"), dict):
        fw = dict(v1["factorWeights"])
        if "flow" in fw and "priceVol" not in fw:
            fw["priceVol"] = fw.pop("flow")
        st["factorWeights"].update(fw)

    return {"watchlist": wl, "portfolio": pf, "alerts": al, "settings": st}


def maybe_migrate_v1(config_dir: Path) -> bool:
    """Detect legacy v1 single-file config and automatically migrate losslessly to v2."""
    wl_path = config_dir / "watchlist.json"
    candidates = [
        wl_path,
        config_dir / "watchboard_config.json",
        config_dir / "config.json",
        BASE_DIR / "watchboard_config.json",
        BASE_DIR / "watchlist_v1.json",
    ]
    for cand in candidates:
        if not cand.exists():
            continue
        try:
            data = read_json_file(cand)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if data.get("schemaVersion") == 2 and cand == wl_path:
            return False
        is_v1 = (
            data.get("schemaVersion") in (None, 1, "1", "1.0")
            and any(k in data for k in ("stocks", "codes", "holdings", "watchlist", "items"))
        )
        if not is_v1:
            continue
        # Only migrate root legacy file if v2 watchlist.json does not already exist
        if cand != wl_path and wl_path.exists():
            continue
        migrated = migrate_v1_dict_to_v2(data)
        bak_path = cand.with_name(f"{cand.name}.v1.bak")
        if not bak_path.exists():
            shutil.copy2(cand, bak_path)
        atomic_write_json(config_dir / "watchlist.json", migrated["watchlist"])
        if migrated["portfolio"]["positions"] or not (config_dir / "portfolio.json").exists():
            atomic_write_json(config_dir / "portfolio.json", migrated["portfolio"])
        if migrated["alerts"]["rules"] or not (config_dir / "alerts.json").exists():
            atomic_write_json(config_dir / "alerts.json", migrated["alerts"])
        atomic_write_json(config_dir / "settings.json", migrated["settings"])
        print(f"[watchboard] Auto-migrated v1 config ({cand.name}) -> v2 4-file schema (backup: {bak_path.name})")
        return True
    return False


def load_all_configs(config_dir: Path) -> dict[str, dict[str, Any]]:
    config_dir.mkdir(parents=True, exist_ok=True)
    maybe_migrate_v1(config_dir)

    def _load_or_init(name: str, fallback_fn, write_if_missing: bool = True) -> dict[str, Any]:
        p = config_dir / f"{name}.json"
        ex = config_dir / f"{name}.example.json"
        if p.exists():
            return read_json_file(p)
        if ex.exists() and write_if_missing:
            data = read_json_file(ex)
            atomic_write_json(p, data, keep_backups=0)
            return data
        data = fallback_fn()
        if write_if_missing:
            atomic_write_json(p, data, keep_backups=0)
        return data

    settings = _load_or_init("settings", default_settings, write_if_missing=True)
    watchlist = _load_or_init("watchlist", default_watchlist, write_if_missing=True)
    alerts = _load_or_init("alerts", default_alerts, write_if_missing=True)
    # portfolio.json is private: if missing (e.g. unpacked clean distribution), keep empty in-memory default
    pf_path = config_dir / "portfolio.json"
    if pf_path.exists():
        portfolio = read_json_file(pf_path)
    else:
        portfolio = default_portfolio(str(settings.get("baseCurrency") or "CNY"))

    # Normalize symbols defensively on load
    for it in watchlist.get("items") or []:
        if isinstance(it, dict) and (it.get("symbol") or it.get("code")):
            it["symbol"] = normalize_symbol(str(it.get("symbol") or it.get("code")))
    for pos in portfolio.get("positions") or []:
        if isinstance(pos, dict) and (pos.get("symbol") or pos.get("code")):
            pos["symbol"] = normalize_symbol(str(pos.get("symbol") or pos.get("code")))
    for rule in alerts.get("rules") or []:
        if isinstance(rule, dict) and (rule.get("symbol") or rule.get("code")):
            rule["symbol"] = normalize_symbol(str(rule.get("symbol") or rule.get("code")))

    # radar.json (Horizon X & bilingual tech/stock radar config)
    radar_path = config_dir / "radar.json"
    radar_ex = config_dir / "radar.example.json"
    if radar_path.exists():
        radar_cfg = read_json_file(radar_path)
    elif radar_ex.exists():
        radar_cfg = read_json_file(radar_ex)
    else:
        try:
            import radar_layer  # type: ignore
            radar_cfg = copy.deepcopy(radar_layer.DEFAULT_RADAR_CONFIG)
        except Exception:
            radar_cfg = {"schemaVersion": 2, "enabled": True}

    return {
        "watchlist": watchlist,
        "portfolio": portfolio,
        "alerts": alerts,
        "settings": settings,
        "radar": radar_cfg,
    }


def load_alert_state(state_dir: Path) -> dict[str, Any]:
    p = state_dir / "alert_state.json"
    if not p.exists():
        return {}
    try:
        data = read_json_file(p)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_alert_state(state_dir: Path, alert_state: dict[str, Any]) -> None:
    atomic_write_json(state_dir / "alert_state.json", alert_state, keep_backups=0)


# ---------------------------------------------------------------------------
# 2. Privacy-Isolated Symbol Spec Merger (Agent A NEVER sees portfolio!)
# ---------------------------------------------------------------------------


def build_symbols_spec(
    watchlist: dict[str, Any],
    portfolio: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], set[str]]:
    """
    Build sanitized symbols_spec for Agent A (data_layer.py).
    Strict privacy rule: portfolio share counts, avgCost, cash & accounts are NEVER passed to A.
    """
    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    watchlist_syms: set[str] = set()
    portfolio_only_syms: set[str] = set()

    for it in watchlist.get("items") or []:
        if not isinstance(it, dict):
            continue
        sym = normalize_symbol(str(it.get("symbol") or ""))
        if not sym or sym in seen:
            continue
        seen.add(sym)
        watchlist_syms.add(sym)
        specs.append({
            "symbol": sym,
            "name": str(it.get("name") or ""),
            "group": str(it.get("group") or "默认分组"),
            "assetType": str(it.get("assetType") or "EQUITY").upper(),
            "tags": list(it.get("tags") or []),
            "portfolioOnly": False,
        })

    # Merge portfolio-only holdings WITHOUT any financial amounts
    if isinstance(portfolio, dict):
        for pos in portfolio.get("positions") or []:
            if not isinstance(pos, dict):
                continue
            shares = pos.get("shares") or 0
            if not isinstance(shares, (int, float)) or shares <= 0:
                continue
            sym = normalize_symbol(str(pos.get("symbol") or ""))
            if not sym or sym in seen:
                continue
            seen.add(sym)
            portfolio_only_syms.add(sym)
            specs.append({
                "symbol": sym,
                "name": "",
                "group": "持仓仅跟踪",
                "assetType": "EQUITY",
                "tags": [],
                "portfolioOnly": True,
            })

    # Benchmarks (5 default indices + any custom watchlist benchmarks)
    bm_list = list(DEFAULT_BENCHMARKS)
    for bm in watchlist.get("benchmarks") or []:
        norm_bm = normalize_symbol(str(bm))
        if norm_bm and norm_bm not in bm_list:
            bm_list.append(norm_bm)
    for bm in bm_list:
        if bm not in seen:
            seen.add(bm)
            specs.append({
                "symbol": bm,
                "assetType": "INDEX",
                "isBenchmark": True,
                "portfolioOnly": False,
            })

    return specs, portfolio_only_syms


# ---------------------------------------------------------------------------
# 3. Built-In Deterministic Mock Generator (--mock for Offline Verification)
# ---------------------------------------------------------------------------


def _mock_seed_from_symbol(sym: str) -> int:
    acc = 2166136261
    for ch in sym:
        acc = ((acc ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return acc


def _generate_mock_kline(sym: str, base_price: float, num_days: int = 1280) -> list[dict[str, Any]]:
    seed = _mock_seed_from_symbol(sym)
    state = seed or 1234567
    end_date = dt.date(2026, 12, 31)
    dates: list[dt.date] = []
    cur = end_date
    while len(dates) < num_days:
        if cur.weekday() < 5:
            dates.append(cur)
        cur -= dt.timedelta(days=1)
    dates.reverse()

    price = base_price * 0.72
    bars: list[dict[str, Any]] = []
    for idx, d in enumerate(dates):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        u1 = (state / 0x7FFFFFFF) - 0.5
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        u2 = (state / 0x7FFFFFFF)
        drift = 0.00028 + 0.0004 * math.sin(idx / 55.0 + (seed % 7))
        ret = drift + u1 * 0.032
        open_p = round(max(1.0, price * (1.0 + (u2 - 0.5) * 0.008)), 4)
        close_p = round(max(1.0, price * (1.0 + ret)), 4)
        high_p = round(max(open_p, close_p) * (1.0 + 0.005 + u2 * 0.012), 4)
        low_p = round(max(0.5, min(open_p, close_p) * (1.0 - 0.005 - (1.0 - u2) * 0.012)), 4)
        vol = int(2_500_000 * (0.6 + u2 * 1.4))
        amt = round(vol * close_p, 2)
        bars.append({
            "date": d.isoformat(),
            "open": open_p,
            "close": close_p,
            "high": high_p,
            "low": low_p,
            "volume": vol,
            "amount": amt,
            "turnover": round(0.25 + u2 * 1.6, 3),
        })
        price = close_p
    return bars


def _calc_mock_seed_and_latest_indicators(bars: list[dict[str, Any]], boll_profile: str = "population", window_size: int = 250) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Compute exact indicators & chartSeedState matching indicator_contract_v2.json."""
    n = len(bars)
    closes = [b["close"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]

    # EMA 12 / 26 & MACD
    a12, a26 = 2.0 / 13.0, 2.0 / 27.0
    e12, e26, dea = [], [], []
    for i, c in enumerate(closes):
        if i == 0:
            v12, v26 = c, c
        else:
            v12 = a12 * c + (1.0 - a12) * e12[-1]
            v26 = a26 * c + (1.0 - a26) * e26[-1]
        e12.append(v12)
        e26.append(v26)
        dif = v12 - v26
        dea.append(dif if i == 0 else (0.2 * dif + 0.8 * dea[-1]))

    # KDJ (9,3,3)
    k_list, d_list, j_list = [], [], []
    pk, pd = 50.0, 50.0
    for i, c in enumerate(closes):
        s_idx = max(0, i - 8)
        hhv = max(highs[s_idx : i + 1])
        llv = min(lows[s_idx : i + 1])
        rsv = 50.0 if hhv == llv else (c - llv) / (hhv - llv) * 100.0
        kv = (2.0 / 3.0) * pk + (1.0 / 3.0) * rsv
        dv = (2.0 / 3.0) * pd + (1.0 / 3.0) * kv
        k_list.append(kv)
        d_list.append(dv)
        j_list.append(3.0 * kv - 2.0 * dv)
        pk, pd = kv, dv

    # Wilder RMA RSI (6, 12, 14, 24)
    rsi_vals: dict[int, list[float | None]] = {}
    rsi_rma_hist: dict[int, list[tuple[float, float] | None]] = {}
    for p in (6, 12, 14, 24):
        vals: list[float | None] = [None] * n
        rmas: list[tuple[float, float] | None] = [None] * n
        ag, al = 0.0, 0.0
        for i in range(n):
            if i < p:
                continue
            if i == p:
                sg = sum(max(closes[k] - closes[k - 1], 0.0) for k in range(1, p + 1))
                sl = sum(max(closes[k - 1] - closes[k], 0.0) for k in range(1, p + 1))
                ag, al = sg / p, sl / p
            else:
                delta = closes[i] - closes[i - 1]
                ag = (ag * (p - 1) + max(delta, 0.0)) / p
                al = (al * (p - 1) + max(-delta, 0.0)) / p
            rmas[i] = (ag, al)
            if ag == 0 and al == 0:
                vals[i] = 50.0
            elif al == 0:
                vals[i] = 100.0
            elif ag == 0:
                vals[i] = 0.0
            else:
                vals[i] = 100.0 - 100.0 / (1.0 + ag / al)
        rsi_vals[p] = vals
        rsi_rma_hist[p] = rmas

    seed_state = None
    if n > window_size:
        si = n - window_size - 1
        seed_state = {
            "version": "2.0",
            "windowSize": window_size,
            "fullBarCount": n,
            "seedBarIndex": si,
            "seedBarDate": bars[si]["date"],
            "windowStartDate": bars[si + 1]["date"],
            "prevClose": closes[si],
            "ema": {"12": e12[si], "26": e26[si]},
            "macdDea": dea[si],
            "kdj": {"k": k_list[si], "d": d_list[si]},
            "rsiRma": {
                str(p): (list(rsi_rma_hist[p][si]) if rsi_rma_hist[p][si] is not None else None)
                for p in (6, 12, 14, 24)
            },
            "recentHighs8": highs[max(0, si - 7) : si + 1],
            "recentLows8": lows[max(0, si - 7) : si + 1],
            "recentCloses19": closes[max(0, si - 18) : si + 1],
        }

    def _sma(p: int) -> float | None:
        return sum(closes[-p:]) / p if n >= p else None

    sma20 = _sma(20)
    sma250 = _sma(250)
    denom = 19 if boll_profile == "sample" else 20
    boll_std = math.sqrt(sum((c - sma20) ** 2 for c in closes[-20:]) / denom) if sma20 is not None else None
    boll_up = (sma20 + 2 * boll_std) if boll_std is not None else None
    boll_low = (sma20 - 2 * boll_std) if boll_std is not None else None
    last_c = closes[-1]
    pct_b = ((last_c - boll_low) / (boll_up - boll_low)) if (boll_up is not None and boll_low is not None and boll_up > boll_low) else None

    high52 = max(highs[-250:]) if n >= 1 else None
    low52 = min(lows[-250:]) if n >= 1 else None
    pos52 = ((last_c - low52) / (high52 - low52) * 100.0) if (high52 and low52 and high52 > low52) else None
    dd52 = ((last_c / high52 - 1.0) * 100.0) if high52 else None

    dif_last = e12[-1] - e26[-1]
    hist_last = 2.0 * (dif_last - dea[-1])
    rsi14 = rsi_vals[14][-1]
    score = 50.0 + (12.0 if hist_last > 0 else -10.0) + (8.0 if sma20 and last_c > sma20 else -8.0) + ((rsi14 - 50.0) * 0.3 if rsi14 else 0.0)
    score = max(10.0, min(92.0, score))
    label = "偏强多头" if score >= 65 else ("偏弱谨慎" if score <= 38 else "震荡中性")

    indicators = {
        "sma": {"sma5": _sma(5), "sma10": _sma(10), "sma20": sma20, "sma60": _sma(60), "sma120": _sma(120), "sma250": sma250},
        "ema": {"ema12": e12[-1], "ema26": e26[-1]},
        "maAlignment": {"maAlignment": "BULL" if (sma20 and _sma(5) and _sma(5) > sma20) else "MIXED"},
        "bias": {"bias20": ((last_c / sma20 - 1) * 100.0) if sma20 else None, "bias250": ((last_c / sma250 - 1) * 100.0) if sma250 else None},
        "macd": {"dif": dif_last, "dea": dea[-1], "hist": hist_last, "signal": "BULL" if hist_last > 0 else "BEAR"},
        "rsi": {"rsi6": rsi_vals[6][-1], "rsi12": rsi_vals[12][-1], "rsi14": rsi14, "rsi24": rsi_vals[24][-1]},
        "kdj": {"k": k_list[-1], "d": d_list[-1], "j": j_list[-1], "signal": "BULL" if k_list[-1] > d_list[-1] else "BEAR"},
        "boll": {"profile": boll_profile, "mid": sma20, "up": boll_up, "low": boll_low, "pctB": pct_b, "bandwidthPct": ((boll_up - boll_low) / sma20 * 100.0) if (sma20 and boll_up and boll_low) else None},
        "atr14": {"atr14": round(last_c * 0.021, 3), "atrPct": 2.1},
        "dmi": {"plusDi": 24.5, "minusDi": 18.2, "adx14": 22.8},
        "obv": {"obvSlope20Pct": 4.2},
        "vwap20": {"vwap20": sma20, "vwapBiasPct": ((last_c / sma20 - 1) * 100.0) if sma20 else None},
        "volumeRatio": {"volRatio5": 1.12, "intradayVolRatio": 1.05},
        "mfi14": {"mfi14": 54.6},
        "cmf20": {"cmf20": 0.082},
        "returns": {
            "ret20d": ((last_c / closes[-21] - 1) * 100.0) if n > 21 else None,
            "ret60d": ((last_c / closes[-61] - 1) * 100.0) if n > 61 else None,
            "ytdRet": ((last_c / closes[-240] - 1) * 100.0) if n > 240 else None,
        },
        "historicalVolatility": {"hv20": 23.4, "hv60": 25.1},
        "range52w": {"high52w": high52, "low52w": low52, "pos52wPct": pos52, "ddFrom52wHighPct": dd52},
        "maxDd250Pct": {"maxDd250Pct": -16.4},
        "relativeStrength": {"rs60": 3.4},
        "betaCorr": {"beta250": 1.05},
        "sharpe250": {"sharpe250": 0.86},
        "pivots": {"support20": min(lows[-20:]), "resistance20": max(highs[-20:])},
        "divergence": {"bullish": False, "bearish": False},
        "mtfResonance": "日周同步偏强" if score >= 60 else "日周震荡",
        "techSummary": {
            "score": round(score, 1),
            "label": label,
            "weeklyResonance": "日周同步偏强" if score >= 60 else "日周震荡",
            "isChoppy": bool(40.0 <= score <= 58.0),
            "r2": round(0.18 if (40.0 <= score <= 58.0) else 0.72, 2),
        },
    }
    return indicators, seed_state


def generate_mock_board(configs: dict[str, dict[str, Any]], alert_state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a complete, realistic, contract-v2-compliant mock board for offline UI/QA testing."""
    t0 = time.perf_counter()
    wl = configs["watchlist"]
    pf_cfg = configs["portfolio"]
    al_cfg = configs["alerts"]
    st_cfg = configs["settings"]
    boll_profile = str(st_cfg.get("bollProfile") or "population")

    specs, po_syms = build_symbols_spec(wl, pf_cfg)

    base_prices = {
        "SH:600519": 1525.0, "SZ:300750": 258.0, "SH:510300": 4.02,
        "HK:00700": 418.0, "HK:09988": 89.5, "HK:02800": 20.85,
        "US:AAPL": 236.5, "US:NVDA": 138.2, "US:BABA": 91.4,
        "US:QQQ": 518.6, "US:SPY": 592.4, "US:BRK.B": 456.2,
    }
    industries = {
        "SH:600519": ("食品饮料", "NON_FINANCIAL", "MAIN", None),
        "SZ:300750": ("电力设备", "NON_FINANCIAL", "GEM", None),
        "SH:510300": ("宽基ETF", "NON_FINANCIAL", "MAIN", None),
        "HK:00700": ("互联网服务", "NON_FINANCIAL", "HK_MAIN", 100),
        "HK:09988": ("电商平台", "NON_FINANCIAL", "HK_MAIN", 100),
        "HK:02800": ("宽基ETF", "NON_FINANCIAL", "HK_MAIN", 500),
        "US:AAPL": ("消费电子", "NON_FINANCIAL", "US_REGULAR", None),
        "US:NVDA": ("半导体", "NON_FINANCIAL", "US_REGULAR", None),
        "US:BABA": ("中概互联网", "NON_FINANCIAL", "US_REGULAR", None),
        "US:QQQ": ("宽基ETF", "NON_FINANCIAL", "US_REGULAR", None),
        "US:SPY": ("宽基ETF", "NON_FINANCIAL", "US_REGULAR", None),
        "US:BRK.B": ("保险金融", "INSURANCE", "US_REGULAR", None),
    }

    fx_matrix = {
        "USD": {"USD": 1.0, "CNY": 7.2450, "HKD": 7.7820},
        "CNY": {"USD": 1.0 / 7.2450, "CNY": 1.0, "HKD": 7.7820 / 7.2450},
        "HKD": {"USD": 1.0 / 7.7820, "CNY": 7.2450 / 7.7820, "HKD": 1.0},
    }
    prev_fx_matrix = {
        "USD": {"USD": 1.0, "CNY": 7.2310, "HKD": 7.7790},
        "CNY": {"USD": 1.0 / 7.2310, "CNY": 1.0, "HKD": 7.7790 / 7.2310},
        "HKD": {"USD": 1.0 / 7.7790, "CNY": 7.2310 / 7.7790, "HKD": 1.0},
    }

    rows: list[dict[str, Any]] = []
    klines: dict[str, list[dict[str, Any]]] = {}
    dca_series: dict[str, list[dict[str, Any]]] = {}
    dca_candidates = list((wl.get("dcaDefaults") or {}).get("candidates") or ["SH:510300", "HK:02800", "US:QQQ", "US:SPY"])

    for spec in specs:
        if spec.get("isBenchmark") or spec.get("assetType") == "INDEX":
            continue
        sym = spec["symbol"]
        mkt = infer_market_from_symbol(sym)
        ccy = infer_currency_from_symbol(sym)
        bp = base_prices.get(sym, 100.0 + (_mock_seed_from_symbol(sym) % 90))
        ind_name, sec_type, board_type, lot = industries.get(sym, ("综合行业", "NON_FINANCIAL", "US_REGULAR" if mkt == "US" else ("HK_MAIN" if mkt == "HK" else "MAIN"), 100 if mkt == "HK" else None))
        is_etf = spec.get("assetType") == "ETF"
        is_adr = spec.get("assetType") == "ADR"

        full_bars = _generate_mock_kline(sym, bp, num_days=1300 if sym in dca_candidates else 400)
        klines[sym] = full_bars
        if sym in dca_candidates:
            dca_series[sym] = [{"date": b["date"], "close": b["close"]} for b in full_bars]

        indicators, seed_state = _calc_mock_seed_and_latest_indicators(full_bars, boll_profile=boll_profile, window_size=250)
        last_b = full_bars[-1]
        prev_b = full_bars[-2]
        chg = round(last_b["close"] - prev_b["close"], 4)
        pct = round((chg / prev_b["close"]) * 100.0, 2)

        ext_hours = None
        if mkt == "US" and sym in ("US:AAPL", "US:NVDA", "US:QQQ"):
            ext_p = round(last_b["close"] * 1.0068, 2)
            ext_hours = {
                "session": "POST",
                "price": ext_p,
                "change": round(ext_p - last_b["close"], 2),
                "pct": 0.68,
                "time": "2026-12-31 17:42:00-05:00",
                "source": "mock_yahoo_v8",
            }

        # Report currency mismatch realistic for HK China tech (HK:00700 / HK:09988) & US ADR (US:BABA)
        rep_ccy = "CNY" if sym in ("HK:00700", "HK:09988", "US:BABA") else ccy
        ccy_mismatch = (not is_etf) and (rep_ccy != ccy)
        std_name = "CAS" if mkt == "CN" else ("IFRS" if mkt == "HK" else "US-GAAP")

        seed_num = _mock_seed_from_symbol(sym) % 100
        pe_val = None if is_etf else round(12.0 + (seed_num % 28), 1)
        pb_val = None if is_etf else round(1.5 + (seed_num % 60) / 10.0, 2)
        roe_val = None if is_etf else round(11.0 + (seed_num % 22), 1)
        gm_val = None if (is_etf or sec_type != "NON_FINANCIAL") else round(32.0 + (seed_num % 45), 1)
        nm_val = None if is_etf else round(14.0 + (seed_num % 28), 1)

        hist_periods = []
        if not is_etf:
            for q_idx in range(12):
                yr = 2024 + (q_idx // 4)
                qtr = (q_idx % 4) + 1
                hist_periods.append({
                    "reportDate": f"{yr}-{qtr * 3:02d}-30",
                    "periodType": f"Q{qtr}",
                    "roePct": round((roe_val or 15.0) - 2.0 + q_idx * 0.25, 2),
                    "grossMarginPct": round((gm_val or 40.0) - 1.5 + math.sin(q_idx) * 1.4, 2) if gm_val is not None else None,
                    "netMarginPct": round((nm_val or 18.0) - 1.0 + q_idx * 0.18, 2),
                })

        factor_clusters = {
            "value": {"score": round(35.0 + ((seed_num * 3) % 58), 1), "z": round(((seed_num * 3) % 58 - 25) / 20.0, 3)},
            "quality": {"score": round(40.0 + ((seed_num * 5) % 55), 1), "z": round(((seed_num * 5) % 55 - 22) / 20.0, 3)},
            "growth": {"score": round(32.0 + ((seed_num * 7) % 62), 1), "z": round(((seed_num * 7) % 62 - 28) / 20.0, 3)},
            "momentum": {"score": round(30.0 + ((seed_num * 11) % 64), 1), "z": round(((seed_num * 11) % 64 - 30) / 20.0, 3)},
            "lowVol": {"score": round(38.0 + ((seed_num * 13) % 54), 1), "z": round(((seed_num * 13) % 54 - 24) / 20.0, 3)},
            "priceVol": {"score": round(36.0 + ((seed_num * 17) % 56), 1), "z": round(((seed_num * 17) % 56 - 25) / 20.0, 3)},
        }

        anns = [
            {
                "id": f"ann_{sym}_1",
                "title": f"{spec.get('name') or sym} 2026 Third Quarter Results Announcement" if mkt == "US" else f"{spec.get('name') or sym} 2026年第三季度业绩公告",
                "titleZh": f"{spec.get('name') or sym} 2026年第三季度业绩公告",
                "category": "EARNINGS",
                "formType": "10-Q" if mkt == "US" else ("RESULTS" if mkt == "HK" else "三季报"),
                "date": "2026-11-12",
                "url": "https://www.sec.gov" if mkt == "US" else ("https://www1.hkexnews.hk" if mkt == "HK" else "https://www.cninfo.com.cn"),
                "docFormat": "HTML" if mkt == "US" else "PDF",
                "lang": "EN" if mkt == "US" else "ZH",
            },
            {
                "id": f"ann_{sym}_2",
                "title": f"{spec.get('name') or sym} Share Repurchase & Dividend Update" if mkt == "US" else f"{spec.get('name') or sym} 关于股份回购及中期分红实施进展公告",
                "titleZh": f"{spec.get('name') or sym} 关于股份回购及中期分红实施进展公告",
                "category": "DIVIDEND_BUYBACK",
                "formType": "8-K" if mkt == "US" else "公告",
                "date": "2026-12-05",
                "url": "https://www.sec.gov" if mkt == "US" else ("https://www1.hkexnews.hk" if mkt == "HK" else "https://www.cninfo.com.cn"),
                "docFormat": "PDF",
                "lang": "EN" if mkt == "US" else "ZH",
            },
        ]

        rows.append({
            "symbol": sym,
            "inputCode": sym,
            "name": spec.get("name") or sym,
            "group": spec.get("group") or "默认分组",
            "market": mkt,
            "exchange": sym.split(":")[0],
            "assetType": spec.get("assetType") or "EQUITY",
            "sectorType": sec_type,
            "industry": ind_name,
            "boardType": board_type,
            "isST": False,
            "isADR": is_adr,
            "priceLimitPct": 20.0 if board_type in ("GEM", "STAR") else (10.0 if mkt == "CN" else None),
            "currency": ccy,
            "benchmarkSymbol": "IDX:SH000300" if mkt == "CN" else ("IDX:HKHSI" if mkt == "HK" else "IDX:USSPX"),
            "portfolioOnly": sym in po_syms,
            "tags": list(spec.get("tags") or []),
            "quote": {
                "price": last_b["close"],
                "prevClose": prev_b["close"],
                "open": last_b["open"],
                "high": last_b["high"],
                "low": last_b["low"],
                "change": chg,
                "pct": pct,
                "volume": last_b["volume"],
                "amount": last_b["amount"],
                "currency": ccy,
                "boardLot": lot,
                "turnover": last_b["turnover"],
                "volRatio": 1.08,
                "peTtm": pe_val,
                "peType": "TTM",
                "pb": pb_val,
                "totalCap": round(last_b["close"] * 1_800_000_000, 2),
                "floatCap": round(last_b["close"] * 1_500_000_000, 2),
                "quoteTime": "2026-12-31 15:00:00",
                "marketState": "CLOSED",
                "extendedHours": ext_hours,
                "source": "mock_v2",
                "status": "ok",
                "isStale": False,
            },
            "klineMeta": {
                "source": "mock_v2",
                "adjustMethod": "qfq_geometric",
                "count": len(full_bars),
                "startDate": full_bars[0]["date"],
                "endDate": full_bars[-1]["date"],
                "lastBarComplete": True,
                "isShortHistory": False,
                "qualityWarning": None,
                "status": "ok",
                "isStale": False,
            },
            "etfMeta": ({
                "aum": 128_000_000_000.0,
                "trackingIndex": "宽基指数",
                "iopv": round(last_b["close"] * 0.9962, 4),
                "premiumDiscountPct": round(0.38 if sym == "US:QQQ" else -0.12, 2),
                "navStatus": "实时估算" if mkt == "CN" else "T-1净值",
                "expenseRatio": 0.15,
                "dividendYieldTtm": 2.1,
            } if is_etf else None),
            "indicators": indicators,
            "chartSeedState": seed_state,
            "fundamentalMetrics": None if is_etf else {
                "periodType": "Q3" if mkt != "HK" else "H1",
                "reportDate": "2026-09-30" if mkt != "HK" else "2026-06-30",
                "peTtm": pe_val,
                "pb": pb_val,
                "psTtm": round(2.2 + (seed_num % 10), 2),
                "dividendYieldPct": round(0.8 + (seed_num % 35) / 10.0, 2),
                "roeTtmPct": roe_val,
                "grossMarginPct": gm_val,
                "netMarginPct": nm_val,
                "revenueYoyPct": round(6.5 + (seed_num % 24), 1),
                "revenueYoyTag": "NORMAL",
                "netIncomeYoyPct": round(8.0 + (seed_num % 28), 1),
                "netIncomeYoyTag": "NORMAL",
                "revenueCagr3yPct": round(7.2 + (seed_num % 16), 1),
                "ocfToNetIncome": None if sec_type != "NON_FINANCIAL" else 1.15,
                "debtToAssetsPct": round(34.0 + (seed_num % 35), 1),
                "reportCurrency": rep_ccy,
                "currencyMismatchWithQuote": ccy_mismatch,
            },
            "factorScore": {
                "clusters": factor_clusters,
                "marketSampleSize": 3,
                "backtestEligible": False,
            },
            "fundamentals": {
                "status": "exempt" if is_etf else "ok",
                "source": "mock_f10",
                "reason": "ETF_EXEMPT" if is_etf else None,
                "accountingStandard": std_name,
                "reportCurrency": rep_ccy,
                "currencyMismatchWithQuote": ccy_mismatch,
                "latest": hist_periods[-1] if hist_periods else None,
                "history": hist_periods,
            },
            "announcements": {
                "status": "ok",
                "source": "sec_edgar" if mkt == "US" else ("hkexnews" if mkt == "HK" else "cninfo"),
                "items": anns,
            },
        })

    # Compute mock portfolio summary with exact regular price + extendedHoursOverlay + prevMatrix FX attribution
    base_ccy = str(pf_cfg.get("baseCurrency") or st_cfg.get("baseCurrency") or "CNY").upper()
    row_map = {r["symbol"]: r for r in rows}
    pos_out = []
    equity_base = 0.0
    cost_base = 0.0
    day_asset_pnl = 0.0
    day_fx_pnl = 0.0
    day_cross_pnl = 0.0
    ext_delta_base = 0.0
    ext_items = []
    mkt_exp: dict[str, float] = {}
    ccy_exp: dict[str, float] = {}
    sec_exp: dict[str, float] = {}

    for pos in pf_cfg.get("positions") or []:
        sym = normalize_symbol(str(pos.get("symbol") or ""))
        shares = float(pos.get("shares") or 0)
        if shares <= 0 or sym not in row_map:
            continue
        r = row_map[sym]
        q = r["quote"]
        ccy = str(pos.get("currency") or r["currency"]).upper()
        fx_now = fx_matrix[ccy][base_ccy]
        fx_prev = prev_fx_matrix[ccy][base_ccy]
        price = float(q["price"])
        prev_c = float(q["prevClose"])
        avg_cost = float(pos.get("avgCost") or price)

        mv_nat = shares * price
        mv_base = mv_nat * fx_now
        c_base = shares * avg_cost * fx_now
        a_pnl = shares * (price - prev_c) * fx_prev
        f_pnl = shares * prev_c * (fx_now - fx_prev)
        x_pnl = shares * (price - prev_c) * (fx_now - fx_prev)
        d_pnl = a_pnl + f_pnl + x_pnl
        t_pnl = (price - avg_cost) * shares * fx_now
        t_pct = ((price / avg_cost - 1.0) * 100.0) if avg_cost > 0 else 0.0

        equity_base += mv_base
        cost_base += c_base
        day_asset_pnl += a_pnl
        day_fx_pnl += f_pnl
        day_cross_pnl += x_pnl

        mkt_exp[r["market"]] = mkt_exp.get(r["market"], 0.0) + mv_base
        ccy_exp[ccy] = ccy_exp.get(ccy, 0.0) + mv_base
        sec_exp[r["industry"]] = sec_exp.get(r["industry"], 0.0) + mv_base

        if q.get("extendedHours") and q["extendedHours"].get("price"):
            ext_p = float(q["extendedHours"]["price"])
            ed = shares * (ext_p - price) * fx_now
            ext_delta_base += ed
            ext_items.append({"symbol": sym, "session": q["extendedHours"]["session"], "deltaPnlBase": round(ed, 2)})

        pos_out.append({
            "symbol": sym,
            "name": r["name"],
            "market": r["market"],
            "currency": ccy,
            "shares": shares,
            "avgCost": avg_cost,
            "price": price,
            "marketValueNative": round(mv_nat, 2),
            "marketValueBase": round(mv_base, 2),
            "dayPnlBase": round(d_pnl, 2),
            "totalPnlBase": round(t_pnl, 2),
            "totalPnlPct": round(t_pct, 2),
            "account": pos.get("account") or "",
            "note": pos.get("note") or "",
        })

    cash_base = 0.0
    for c_k, c_v in (pf_cfg.get("cash") or {}).items():
        ck = str(c_k).upper()
        if isinstance(c_v, (int, float)) and ck in fx_matrix:
            val_b = float(c_v) * fx_matrix[ck][base_ccy]
            cash_base += val_b
            ccy_exp[ck] = ccy_exp.get(ck, 0.0) + val_b

    total_nav = equity_base + cash_base
    hhi = 0.0
    for p in pos_out:
        w = (p["marketValueBase"] / total_nav * 100.0) if total_nav > 0 else 0.0
        p["weightPct"] = round(w, 2)
        hhi += w * w

    day_total = day_asset_pnl + day_fx_pnl + day_cross_pnl
    total_pnl = equity_base - cost_base
    portfolio_obj = {
        "baseCurrency": base_ccy,
        "summary": {
            "baseCurrency": base_ccy,
            "totalNavBase": round(total_nav, 2),
            "equityValueBase": round(equity_base, 2),
            "cashValueBase": round(cash_base, 2),
            "dayPnlBase": round(day_total, 2),
            "dayPnlPct": round((day_total / (total_nav - day_total) * 100.0), 2) if (total_nav - day_total) > 0 else 0.0,
            "dayPricePnlBase": round(day_asset_pnl, 2),
            "dayFxPnlBase": round(day_fx_pnl, 2),
            "dayCrossPnlBase": round(day_cross_pnl, 2),
            "totalPnlBase": round(total_pnl, 2),
            "totalPnlPct": round((total_pnl / cost_base * 100.0), 2) if cost_base > 0 else 0.0,
        },
        "positions": pos_out,
        "marketExposure": {k: round(v / equity_base * 100.0, 2) for k, v in mkt_exp.items()} if equity_base > 0 else {},
        "currencyExposure": {k: round(v / total_nav * 100.0, 2) for k, v in ccy_exp.items()} if total_nav > 0 else {},
        "sectorExposure": {k: round(v / equity_base * 100.0, 2) for k, v in sec_exp.items()} if equity_base > 0 else {},
        "concentration": {"hhi": round(hhi, 1), "warnings": []},
        "extendedHoursOverlay": {
            "deltaPnlBase": round(ext_delta_base, 2),
            "indicativeNavBase": round(total_nav + ext_delta_base, 2),
            "items": ext_items,
        } if ext_items else None,
    }

    benchmarks = {
        "IDX:SH000300": {"symbol": "IDX:SH000300", "name": "沪深300", "market": "CN", "currency": "CNY", "quote": {"price": 3968.42, "change": 24.18, "pct": 0.61}, "status": "ok"},
        "IDX:HKHSI": {"symbol": "IDX:HKHSI", "name": "恒生指数", "market": "HK", "currency": "HKD", "quote": {"price": 20124.55, "change": 182.30, "pct": 0.91}, "status": "ok"},
        "IDX:HKHSTECH": {"symbol": "IDX:HKHSTECH", "name": "恒生科技", "market": "HK", "currency": "HKD", "quote": {"price": 4562.18, "change": 64.90, "pct": 1.44}, "status": "ok"},
        "IDX:USSPX": {"symbol": "IDX:USSPX", "name": "标普500", "market": "US", "currency": "USD", "quote": {"price": 5948.72, "change": 31.45, "pct": 0.53}, "status": "ok"},
        "IDX:USNDX": {"symbol": "IDX:USNDX", "name": "纳指100", "market": "US", "currency": "USD", "quote": {"price": 21245.10, "change": 168.40, "pct": 0.80}, "status": "ok"},
    }

    now_utc = dt.datetime.now(dt.timezone.utc)
    now_cn = now_utc + dt.timedelta(hours=8)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    board = {
        "schemaVersion": "2.0",
        "meta": {
            "generatedAtUtc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generatedAtLocal": now_cn.strftime("%Y-%m-%d %H:%M:%S+08:00"),
            "elapsedMs": elapsed_ms,
            "allowCache": True,
            "redacted": False,
            "klineWindowTruncated": False,
            "warnings": [],
            "sessions": {
                "CN": {"tz": "Asia/Shanghai", "utcOffset": "+08:00", "isDst": False, "localDate": now_cn.strftime("%Y-%m-%d"), "asOfLocal": now_cn.strftime("%Y-%m-%d %H:%M:%S"), "state": "CLOSED", "elapsedMinutes": 0, "totalSessionMinutes": 240},
                "HK": {"tz": "Asia/Hong_Kong", "utcOffset": "+08:00", "isDst": False, "localDate": now_cn.strftime("%Y-%m-%d"), "asOfLocal": now_cn.strftime("%Y-%m-%d %H:%M:%S"), "state": "CLOSED", "elapsedMinutes": 0, "totalSessionMinutes": 330},
                "US": {"tz": "America/New_York", "utcOffset": "-05:00", "isDst": False, "localDate": (now_utc - dt.timedelta(hours=5)).strftime("%Y-%m-%d"), "asOfLocal": (now_utc - dt.timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"), "state": "POST", "elapsedMinutes": 390, "totalSessionMinutes": 390},
            },
            "health": {"totalSymbols": len(rows), "quoteOk": len(rows), "klineOk": len(rows), "degradedSymbols": [], "failedTasks": []},
        },
        "fxRates": {
            "base": "USD",
            "asOfDate": "2026-12-31",
            "prevDate": "2026-12-30",
            "source": "mock_frankfurter",
            "isStale": False,
            "matrix": fx_matrix,
            "prevMatrix": prev_fx_matrix,
        },
        "fxHistory": {
            "source": "mock_frankfurter",
            "base": "USD",
            "startDate": "2021-01-01",
            "endDate": "2026-12-31",
            "isStale": False,
            "series": [{"date": "2026-12-31", "USD_CNY": 7.245, "USD_HKD": 7.782, "HKD_CNY": round(7.245 / 7.782, 4)}],
        },
        "groups": list(wl.get("groups") or []),
        "benchmarks": benchmarks,
        "rows": rows,
        "klines": klines,
        "dca": {
            "defaultSymbol": (wl.get("dcaDefaults") or {}).get("defaultSymbol") or "SH:510300",
            "candidates": dca_candidates,
            "snapshots": {},
            "series": dca_series,
        },
        "portfolio": portfolio_obj,
        "factors": {
            "byMarket": {
                m: {
                    "sampleSize": len([r for r in rows if r["market"] == m and r["assetType"] != "ETF"]),
                    "backtestEligible": False,
                    "rows": [r["symbol"] for r in rows if r["market"] == m and r["assetType"] != "ETF"],
                }
                for m in ("CN", "HK", "US")
            },
            "rankIc": {
                "horizonDays": 20,
                "nonOverlapping": True,
                "sampleSufficient": False,
                "warning": "Mock 模式示例检验（实际截面样本 < 15 只，结果仅供参考）",
                "factors": {
                    "momentum": {"meanRankIc": 0.048, "icir": 0.62, "winRatePct": 61.5, "periods": 13, "crossSectionSize": len(rows), "sampleSufficient": False},
                    "lowVol": {"meanRankIc": 0.031, "icir": 0.44, "winRatePct": 53.8, "periods": 13, "crossSectionSize": len(rows), "sampleSufficient": False},
                    "priceVol": {"meanRankIc": 0.022, "icir": 0.29, "winRatePct": 53.8, "periods": 13, "crossSectionSize": len(rows), "sampleSufficient": False},
                },
            },
        },
        "alerts": {"activeAlerts": [], "newlyTriggered": [], "recentHistory": []},
        "calendarEvents": [],
        "radar": _build_radar_safe(configs.get("radar"), allow_cache=True, use_mock=True),
        "sources": {
            "quote": "mock_v2",
            "kline": "mock_v2",
            "fundamental": "mock_f10",
            "announcement": "mock_official",
            "fx": "mock_frankfurter",
            "calendar": "phase2_pending",
        },
    }

    alert_result = {
        "newlyTriggered": [],
        "activeAlerts": [],
        "nextAlertState": copy.deepcopy(alert_state),
        "needsFullRefresh": False,
        "fullRefreshReason": None,
    }
    return board, alert_result


# ---------------------------------------------------------------------------
# 4. Live Pipeline Execution (data_layer -> analytics)
# ---------------------------------------------------------------------------


def run_full_pipeline(
    configs: dict[str, dict[str, Any]],
    alert_state: dict[str, Any],
    allow_cache: bool = True,
    use_mock: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if use_mock:
        return generate_mock_board(configs, alert_state)

    import data_layer  # type: ignore
    import analytics  # type: ignore

    wl = configs["watchlist"]
    pf = configs["portfolio"]
    al = configs["alerts"]
    st = configs["settings"]

    specs, po_syms = build_symbols_spec(wl, pf)
    raw_board = data_layer.fetch_all(specs, st, allow_cache=allow_cache, include_fx_history=True)

    # Ensure portfolioOnly flags, groups & DCA candidates are populated cleanly
    for row in raw_board.get("rows") or []:
        if isinstance(row, dict):
            sym = row.get("symbol")
            if sym in po_syms:
                row["portfolioOnly"] = True
            elif "portfolioOnly" not in row:
                row["portfolioOnly"] = False

    if not raw_board.get("groups"):
        raw_board["groups"] = list(wl.get("groups") or [])

    dca_def = wl.get("dcaDefaults") or {}
    dca_obj = raw_board.setdefault("dca", {})
    dca_obj.setdefault("defaultSymbol", dca_def.get("defaultSymbol") or "SH:510300")
    if not dca_obj.get("candidates"):
        dca_obj["candidates"] = list(dca_def.get("candidates") or ["SH:510300", "HK:02800", "US:QQQ", "US:SPY"])
    dca_series = dca_obj.setdefault("series", {})
    for csym in dca_obj["candidates"]:
        if csym not in dca_series and csym in (raw_board.get("klines") or {}):
            dca_series[csym] = [
                {"date": b["date"], "close": b["close"]}
                for b in raw_board["klines"][csym]
                if isinstance(b, dict) and b.get("date") and b.get("close") is not None
            ]

    board, alert_result = analytics.enrich_full(
        raw_board, pf, al, alert_state, st, compute_profile="phase1_core"
    )
    board["radar"] = _build_radar_safe(configs.get("radar"), allow_cache=allow_cache, use_mock=False)
    return board, alert_result


def _build_radar_safe(
    radar_cfg: dict[str, Any] | None,
    allow_cache: bool = True,
    use_mock: bool = False,
) -> dict[str, Any] | None:
    try:
        import radar_layer  # type: ignore
        if use_mock:
            return radar_layer.generate_mock_radar(radar_cfg)
        return radar_layer.fetch_radar(radar_cfg, allow_cache=allow_cache)
    except Exception as exc:
        return {
            "schemaVersion": "2.2",
            "enabled": True,
            "inspiredBy": "Thysrael/Horizon",
            "generatedAtUtc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generatedAtLocal": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M UTC+8"),
            "elapsedMs": 0.0,
            "fromCache": False,
            "isStale": True,
            "xProviderMode": "error",
            "windowHours": 12,
            "topics": [],
            "trackedXAccounts": [],
            "brief12h": {"totalItems": 0, "count12h": 0, "xCount": 0, "zhCount": 0, "enCount": 0, "hotTickers": [], "sections": [], "markdown": ""},
            "items": [],
            "sourceHealth": [{"id": "radar_layer", "name": "Horizon Radar", "type": "x", "status": "degraded", "fetched": 0, "error": str(exc)[:120], "elapsedMs": 0.0}],
        }


def run_fast_quote_pipeline(
    prev_board: dict[str, Any] | None,
    configs: dict[str, dict[str, Any]],
    alert_state: dict[str, Any],
    allow_cache: bool = False,
    use_mock: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if use_mock:
        if prev_board is not None:
            return prev_board, {
                "newlyTriggered": [],
                "activeAlerts": [],
                "nextAlertState": copy.deepcopy(alert_state),
                "needsFullRefresh": False,
                "fullRefreshReason": None,
            }
        return generate_mock_board(configs, alert_state)

    import data_layer  # type: ignore
    import analytics  # type: ignore

    specs, _ = build_symbols_spec(configs["watchlist"], configs["portfolio"])
    quotes_bundle = data_layer.fetch_quotes_only(specs, configs["settings"], allow_cache=allow_cache)
    board, alert_res = analytics.enrich_quotes_fast(
        quotes_bundle,
        prev_board,
        configs["portfolio"],
        configs["alerts"],
        alert_state,
        configs["settings"],
    )
    if isinstance(prev_board, dict) and prev_board.get("radar") and not board.get("radar"):
        board["radar"] = copy.deepcopy(prev_board["radar"])
    return board, alert_res


# ---------------------------------------------------------------------------
# 5. Six-Location --redact-portfolio Zero-Leak Scrubber & Payload Trimmer
# ---------------------------------------------------------------------------


def _scrub_symbol_refs(obj: Any, banned: set[str]) -> Any:
    """Recursively strip any dict keys or list entries referencing banned portfolioOnly symbols."""
    if not banned:
        return obj
    if isinstance(obj, list):
        out = []
        for item in obj:
            if isinstance(item, str):
                if item in banned or any(b in item for b in banned):
                    continue
                out.append(item)
            elif isinstance(item, dict):
                sym = item.get("symbol") or item.get("code")
                if isinstance(sym, str) and sym in banned:
                    continue
                # Check if any string value in warning/task dict directly mentions a banned symbol
                if any(isinstance(v, str) and any(b in v for b in banned) for v in item.values()):
                    continue
                out.append(_scrub_symbol_refs(item, banned))
            else:
                out.append(item)
        return out
    if isinstance(obj, dict):
        out_d = {}
        for k, v in obj.items():
            ks = str(k)
            if ks in banned or any(b in ks for b in banned):
                continue
            out_d[k] = _scrub_symbol_refs(v, banned)
        return out_d
    return obj


def redact_board_and_config(
    board: dict[str, Any],
    configs: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Thoroughly strip portfolio data and ALL 6 payload locations of portfolioOnly symbols
    so --redact-portfolio produces zero side-channel leakage.
    """
    b = copy.deepcopy(board)
    cfg = copy.deepcopy(configs)

    wl_syms = {
        normalize_symbol(str(it.get("symbol") or ""))
        for it in (cfg.get("watchlist", {}).get("items") or [])
        if isinstance(it, dict) and it.get("symbol")
    }
    po_syms: set[str] = set()
    for row in b.get("rows") or []:
        if isinstance(row, dict) and row.get("portfolioOnly") is True and row.get("symbol"):
            po_syms.add(str(row["symbol"]))
    for pos in (cfg.get("portfolio") or {}).get("positions") or []:
        if isinstance(pos, dict) and pos.get("symbol"):
            s = normalize_symbol(str(pos["symbol"]))
            if s and s not in wl_syms:
                po_syms.add(s)

    # Location 1: board.portfolio & config.portfolio
    b["portfolio"] = None
    cfg["portfolio"] = None
    meta = b.setdefault("meta", {})
    meta["redacted"] = True

    # Location 2: board.rows
    b["rows"] = [
        r for r in (b.get("rows") or [])
        if isinstance(r, dict) and not r.get("portfolioOnly") and str(r.get("symbol") or "") not in po_syms
    ]

    # Location 3: board.klines
    if isinstance(b.get("klines"), dict):
        for sym in list(po_syms):
            b["klines"].pop(sym, None)

    # Location 4: board.factors & board.corrMatrix
    if b.get("factors") is not None:
        b["factors"] = _scrub_symbol_refs(b["factors"], po_syms)
    if b.get("corrMatrix") is not None:
        b["corrMatrix"] = _scrub_symbol_refs(b["corrMatrix"], po_syms)
    if b.get("correlationMatrix") is not None:
        b["correlationMatrix"] = _scrub_symbol_refs(b["correlationMatrix"], po_syms)

    # Location 5: board.alerts & config.alerts
    if isinstance(b.get("alerts"), dict):
        b["alerts"] = _scrub_symbol_refs(b["alerts"], po_syms)
    if isinstance(cfg.get("alerts"), dict) and isinstance(cfg["alerts"].get("rules"), list):
        cfg["alerts"]["rules"] = [
            r for r in cfg["alerts"]["rules"]
            if not (isinstance(r, dict) and str(r.get("symbol") or "") in po_syms)
        ]

    # Location 6: board.meta.health, board.meta.warnings, board.dca, board.calendarEvents
    if isinstance(meta.get("health"), dict):
        meta["health"] = _scrub_symbol_refs(meta["health"], po_syms)
        rows_now = b["rows"]
        meta["health"]["totalSymbols"] = len(rows_now)
        meta["health"]["quoteOk"] = sum(
            1 for r in rows_now if isinstance(r.get("quote"), dict) and r["quote"].get("status") == "ok"
        )
        meta["health"]["klineOk"] = sum(
            1 for r in rows_now if isinstance(r.get("klineMeta"), dict) and r["klineMeta"].get("status") == "ok"
        )
    if isinstance(meta.get("warnings"), list):
        meta["warnings"] = _scrub_symbol_refs(meta["warnings"], po_syms)
    if isinstance(b.get("dca"), dict):
        b["dca"] = _scrub_symbol_refs(b["dca"], po_syms)
    if isinstance(b.get("calendarEvents"), list):
        b["calendarEvents"] = _scrub_symbol_refs(b["calendarEvents"], po_syms)

    return b, cfg


def _compact_kline_bar(bar: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "date": bar.get("date"),
        "open": round(float(bar["open"]), 4) if bar.get("open") is not None else None,
        "close": round(float(bar["close"]), 4) if bar.get("close") is not None else None,
        "high": round(float(bar["high"]), 4) if bar.get("high") is not None else None,
        "low": round(float(bar["low"]), 4) if bar.get("low") is not None else None,
        "volume": int(bar["volume"]) if bar.get("volume") is not None else 0,
    }
    if bar.get("amount") is not None:
        out["amount"] = round(float(bar["amount"]), 2)
    if bar.get("turnover") is not None:
        out["turnover"] = round(float(bar["turnover"]), 3)
    return out


def prepare_payload_for_ui(
    board: dict[str, Any],
    configs: dict[str, dict[str, Any]],
    runtime: dict[str, Any],
    redact: bool = False,
    kline_window: int = 250,
) -> dict[str, Any]:
    if redact:
        b, cfg = redact_board_and_config(board, configs)
    else:
        b = copy.deepcopy(board)
        cfg = copy.deepcopy(configs)

    # Align klines slice strictly with row.chartSeedState (default 250 bars)
    row_by_sym = {r.get("symbol"): r for r in (b.get("rows") or []) if isinstance(r, dict)}
    raw_klines = b.get("klines") or {}
    trimmed_klines: dict[str, list[dict[str, Any]]] = {}
    for sym, bars in raw_klines.items():
        if not isinstance(bars, list):
            continue
        row = row_by_sym.get(sym)
        seed = (row.get("chartSeedState") if isinstance(row, dict) else None) or {}
        if isinstance(seed, dict) and isinstance(seed.get("daily"), dict):
            seed = seed["daily"]
        win_size = int(seed.get("windowSize") or kline_window) if isinstance(seed, dict) else kline_window
        start_date = seed.get("windowStartDate") if isinstance(seed, dict) else None
        if start_date:
            sliced = [bar for bar in bars if isinstance(bar, dict) and str(bar.get("date") or "") >= str(start_date)]
            if not sliced:
                sliced = bars[-win_size:]
        else:
            sliced = bars[-win_size:]
        trimmed_klines[sym] = [_compact_kline_bar(bar) for bar in sliced if isinstance(bar, dict)]
    b["klines"] = trimmed_klines

    # Compact DCA series to [date, close] tuples for small static snapshot size (<2MB)
    if isinstance(b.get("dca"), dict) and isinstance(b["dca"].get("series"), dict):
        compact_dca: dict[str, list[list[Any]]] = {}
        for sym, pts in b["dca"]["series"].items():
            if not isinstance(pts, list):
                continue
            arr = []
            for p in pts:
                if isinstance(p, dict) and p.get("date") and p.get("close") is not None:
                    arr.append([p["date"], round(float(p["close"]), 4)])
                elif isinstance(p, (list, tuple)) and len(p) >= 2:
                    arr.append([p[0], round(float(p[1]), 4)])
            compact_dca[sym] = arr
        b["dca"]["series"] = compact_dca

    # Compact fxHistory series to essential fields
    if isinstance(b.get("fxHistory"), dict) and isinstance(b["fxHistory"].get("series"), list):
        if len(b["fxHistory"]["series"]) > 400:
            b["fxHistory"]["series"] = b["fxHistory"]["series"][-400:]

    return {
        "board": b,
        "config": cfg,
        "runtime": runtime,
    }


def build_html_document(payload: dict[str, Any]) -> str:
    """Inline all CSS, JS, and Unicode-escaped JSON into a single zero-CDN HTML document."""
    tpl = (UI_DIR / "index.html").read_text(encoding="utf-8")

    css_parts = []
    for rel in CSS_FILES:
        p = UI_DIR / rel
        css_parts.append(f"/* === {rel} === */\n" + p.read_text(encoding="utf-8"))
    inline_css = "\n".join(css_parts)

    js_parts = []
    for rel in JS_FILES:
        p = UI_DIR / rel
        js_parts.append(f"/* === {rel} === */\n" + p.read_text(encoding="utf-8"))
    inline_js = "\n;\n".join(js_parts)

    bootstrap_json = safe_json_for_html(payload)

    html = (
        tpl.replace("/* WB_INLINE_CSS */", inline_css)
        .replace("/* WB_BOOTSTRAP_JSON */", bootstrap_json)
        .replace("/* WB_INLINE_JS */", inline_js)
    )

    # Size budget enforcement (< 2 MB)
    encoded_len = len(html.encode("utf-8"))
    if encoded_len > MAX_STATIC_HTML_BYTES:
        trimmed = copy.deepcopy(payload)
        b = trimmed.get("board") or {}
        if isinstance(b.get("dca"), dict) and isinstance(b["dca"].get("series"), dict):
            cands = set(b["dca"].get("candidates") or [])
            b["dca"]["series"] = {k: v[-1300:] for k, v in b["dca"]["series"].items() if k in cands}
        bootstrap_json = safe_json_for_html(trimmed)
        html = (
            tpl.replace("/* WB_INLINE_CSS */", inline_css)
            .replace("/* WB_BOOTSTRAP_JSON */", bootstrap_json)
            .replace("/* WB_INLINE_JS */", inline_js)
        )
    return html


# ---------------------------------------------------------------------------
# 6. Clean Windows Distribution Packager (--package)
# ---------------------------------------------------------------------------


def build_package_zip(out_zip: Path) -> Path:
    """Create a clean Windows distribution zip excluding all private/cache/state/output files."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    added = 0
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(BASE_DIR):
            root_path = Path(root)
            rel_root = root_path.relative_to(BASE_DIR)
            # Prune excluded directories in-place
            dirs[:] = [d for d in sorted(dirs) if d not in PACKAGE_EXCLUDED_DIRS]

            for fname in sorted(files):
                fpath = root_path / fname
                rel_posix = (rel_root / fname).as_posix()
                if rel_posix in PACKAGE_EXCLUDED_RELPATHS:
                    continue
                if fname.endswith(PACKAGE_EXCLUDED_SUFFIXES) or ".bak" in fname or ".tmp." in fname:
                    continue
                if fname == ".env" or fname.startswith(".env."):
                    continue
                zf.write(fpath, arcname=f"stock_watchboard_v2/{rel_posix}")
                added += 1
    print(f"[watchboard] Clean package written: {out_zip} ({added} files, {out_zip.stat().st_size:,} bytes)")
    return out_zip


# ---------------------------------------------------------------------------
# 6b. Static Website Builder (--build-site for hkfubase.com / ESA / GH Pages)
# ---------------------------------------------------------------------------


def build_static_site(
    board: dict[str, Any],
    configs: dict[str, dict[str, Any]],
    site_dir: Path,
    cname: str = "stock.hkfubase.com",
    include_portfolio: bool = False,
) -> Path:
    """
    Build a publishable static website bundle in site_dir/:
      - index.html (redacted by default unless --include-portfolio is explicitly passed)
      - CNAME (custom domain, e.g. stock.hkfubase.com)
      - robots.txt (disallow crawlers on private watchboard)
      - _headers (Cloudflare Pages / Aliyun ESA Pages security headers)
      - .nojekyll (GitHub Pages compatibility)
    """
    redact_flag = not bool(include_portfolio)
    clean_cname = str(cname or "").strip()
    runtime = {
        "mode": "static",
        "siteMode": True,
        "domain": clean_cname,
        "apiBase": "",
        "apiToken": "",
        "pollIntervalSec": int((configs.get("settings") or {}).get("pollIntervalSec") or 30),
        "redacted": redact_flag,
        "authEnabled": False,
    }
    payload = prepare_payload_for_ui(board, configs, runtime, redact=redact_flag)
    html = build_html_document(payload)

    site_dir.mkdir(parents=True, exist_ok=True)
    index_path = site_dir / "index.html"
    atomic_write_text(index_path, html)

    if clean_cname:
        atomic_write_text(site_dir / "CNAME", clean_cname + "\n")

    atomic_write_text(
        site_dir / "robots.txt",
        "User-agent: *\nDisallow: /\n",
    )

    atomic_write_text(
        site_dir / "_headers",
        (
            "/*\n"
            "  X-Content-Type-Options: nosniff\n"
            "  X-Frame-Options: DENY\n"
            "  Referrer-Policy: no-referrer\n"
            "  X-Robots-Tag: noindex, nofollow\n"
            "  Permissions-Policy: geolocation=(), microphone=(), camera=()\n"
            "  Cache-Control: public, max-age=180, must-revalidate\n"
        ),
    )

    atomic_write_text(site_dir / ".nojekyll", "")

    size_bytes = index_path.stat().st_size
    print(
        f"[watchboard] Static site built: {site_dir} "
        f"(index.html={size_bytes:,} bytes, cname={clean_cname or 'none'}, redacted={redact_flag})"
    )
    return site_dir


# ---------------------------------------------------------------------------
# 7. Dual-Mode Secure Server (--serve, --host, Optional HMAC Cookie Auth & X-WB-Token)
# ---------------------------------------------------------------------------

AUTH_COOKIE_NAME = "wb_session"
AUTH_COOKIE_TTL_SEC = 7 * 24 * 3600


def render_luci_login_html(domain_hint: str = "HKFUBASE") -> str:
    """Self-contained zero-CDN Light LuCI Login Page for password-protected public deployment."""
    safe_brand = (
        str(domain_hint or "HKFUBASE")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self';">
  <title>{safe_brand} · 投研盯盘工作台登录</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; min-height: 100vh;
      background: #f2f5f9; color: #182230;
      font-family: "Inter", "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
      display: flex; align-items: center; justify-content: center;
      padding: 20px;
    }}
    .login-card {{
      width: min(400px, 100%);
      background: #ffffff;
      border: 1px solid #dde4ee;
      border-radius: 10px;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.08);
      overflow: hidden;
    }}
    .login-head {{
      padding: 18px 22px;
      background: #f8fafc;
      border-bottom: 1px solid #dde4ee;
      border-top: 3px solid #0069d6;
      display: flex; align-items: center; gap: 12px;
    }}
    .login-mark {{
      width: 34px; height: 34px; border-radius: 8px;
      background: linear-gradient(135deg, #0069d6, #0052b3);
      color: #fff; font-weight: 800; font-size: 14px;
      display: flex; align-items: center; justify-content: center;
      flex-shrink: 0;
    }}
    .login-title {{ margin: 0; font-size: 16px; font-weight: 800; color: #182230; }}
    .login-sub {{ font-size: 12px; color: #526277; margin-top: 2px; }}
    .login-body {{ padding: 22px; }}
    .field-label {{ display: block; font-size: 12.5px; font-weight: 600; color: #526277; margin-bottom: 6px; }}
    .field-input {{
      width: 100%; padding: 9px 12px; font-size: 13.5px;
      border: 1px solid #c4d0e0; border-radius: 6px;
      background: #ffffff; color: #182230;
      outline: none; transition: border-color 0.15s, box-shadow 0.15s;
    }}
    .field-input:focus {{ border-color: #0069d6; box-shadow: 0 0 0 3px #edf5ff; }}
    .login-btn {{
      margin-top: 16px; width: 100%; padding: 10px 14px;
      border: none; border-radius: 6px;
      background: #0069d6; color: #ffffff;
      font-size: 13.5px; font-weight: 700; cursor: pointer;
      transition: background 0.15s;
    }}
    .login-btn:hover {{ background: #0052b3; }}
    .login-btn:disabled {{ opacity: 0.65; cursor: not-allowed; }}
    .login-err {{
      margin-top: 12px; padding: 8px 11px; border-radius: 6px;
      background: #ffebe9; border: 1px solid rgba(207, 34, 46, 0.3);
      color: #cf222e; font-size: 12px; display: none;
    }}
    .login-foot {{
      padding: 11px 22px; background: #f8fafc;
      border-top: 1px solid #dde4ee;
      font-size: 11.5px; color: #8392a5;
      display: flex; justify-content: space-between;
    }}
  </style>
</head>
<body>
  <div class="login-card">
    <div class="login-head">
      <div class="login-mark">HF</div>
      <div>
        <h1 class="login-title">{safe_brand}</h1>
        <div class="login-sub">三市场投研盯盘工作台 · LuCI 安全认证</div>
      </div>
    </div>
    <form class="login-body" id="wb-login-form" method="post" action="/api/auth/login">
      <label class="field-label" for="wb-auth-pwd">访问密码 (WB_ACCESS_PASSWORD)</label>
      <input class="field-input" id="wb-auth-pwd" name="password" type="password" autocomplete="current-password" required autofocus placeholder="请输入看板访问密码">
      <div class="login-err" id="wb-login-err"></div>
      <button class="login-btn" id="wb-login-submit" type="submit">登录工作台</button>
    </form>
    <div class="login-foot">
      <span>HMAC-SHA256 HttpOnly 会话</span>
      <span>CN / HK / US</span>
    </div>
  </div>
  <script>
    (function () {{
      var form = document.getElementById("wb-login-form");
      var pwd = document.getElementById("wb-auth-pwd");
      var btn = document.getElementById("wb-login-submit");
      var err = document.getElementById("wb-login-err");
      form.addEventListener("submit", function (e) {{
        e.preventDefault();
        err.style.display = "none";
        btn.disabled = true;
        btn.textContent = "验证中...";
        fetch("/api/auth/login", {{
          method: "POST",
          credentials: "same-origin",
          headers: {{ "Content-Type": "application/json", "Accept": "application/json" }},
          body: JSON.stringify({{ password: pwd.value }})
        }}).then(function (r) {{
          return r.json().then(function (d) {{ return {{ ok: r.ok, status: r.status, data: d }}; }});
        }}).then(function (res) {{
          if (res.ok && res.data && res.data.ok) {{
            window.location.replace("/");
          }} else {{
            err.textContent = (res.status === 429)
              ? "尝试次数过多，请稍后再试。"
              : "密码错误，请核对后重试。";
            err.style.display = "block";
            btn.disabled = false;
            btn.textContent = "登录工作台";
            pwd.select();
          }}
        }}).catch(function () {{
          err.textContent = "网络请求失败，请检查服务连接。";
          err.style.display = "block";
          btn.disabled = false;
          btn.textContent = "登录工作台";
        }});
      }});
    }})();
  </script>
</body>
</html>
"""


class WatchboardServerState:
    def __init__(
        self,
        config_dir: Path,
        state_dir: Path,
        use_mock: bool = False,
        allow_cache: bool = True,
        redact: bool = False,
        bind_host: str = "127.0.0.1",
    ) -> None:
        self.config_dir = config_dir
        self.state_dir = state_dir
        self.use_mock = use_mock
        self.allow_cache = allow_cache
        self.redact = redact
        self.bind_host = str(bind_host or "127.0.0.1")
        self.api_token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()

        self.configs = load_all_configs(config_dir)
        self.alert_state = load_alert_state(state_dir)
        self.board: dict[str, Any] = {}
        self.last_full_refresh_utc: str | None = None
        self.last_quote_poll_utc: str | None = None

        # Optional public web access password (env WB_ACCESS_PASSWORD > settings.webAuthPassword)
        env_pwd = os.environ.get("WB_ACCESS_PASSWORD", "").strip()
        cfg_pwd = str((self.configs.get("settings") or {}).get("webAuthPassword") or "").strip()
        self.auth_password: str = env_pwd or cfg_pwd
        self.auth_signing_key: bytes = secrets.token_bytes(32)
        self._login_failures: dict[str, list[float]] = {}

        # needsFullRefresh double lock: max 1 automatic full refresh per local day + 5-min cooldown
        self.auto_refresh_day: str = ""
        self.auto_refresh_count_today: int = 0
        self.last_auto_refresh_mono: float = 0.0
        self.last_auto_refresh_reason: str | None = None
        self.stop_event = threading.Event()

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_password)

    def create_session_cookie_value(self) -> str:
        exp = int(time.time()) + AUTH_COOKIE_TTL_SEC
        nonce = secrets.token_hex(12)
        payload = f"{exp}.{nonce}"
        sig = hmac.new(self.auth_signing_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}.{sig}"

    def verify_session_cookie_value(self, cookie_val: str | None) -> bool:
        if not self.auth_enabled:
            return True
        if not cookie_val or "." not in cookie_val:
            return False
        parts = cookie_val.split(".")
        if len(parts) != 3:
            return False
        exp_s, nonce, sig = parts
        try:
            exp = int(exp_s)
        except ValueError:
            return False
        if exp < int(time.time()):
            return False
        payload = f"{exp_s}.{nonce}"
        expected = hmac.new(self.auth_signing_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def check_login_rate_limit(self, client_ip: str) -> bool:
        now = time.monotonic()
        with self.lock:
            hist = [ts for ts in self._login_failures.get(client_ip, []) if (now - ts) < 300.0]
            self._login_failures[client_ip] = hist
            return len(hist) < 10

    def record_login_failure(self, client_ip: str) -> None:
        now = time.monotonic()
        with self.lock:
            hist = [ts for ts in self._login_failures.get(client_ip, []) if (now - ts) < 300.0]
            hist.append(now)
            self._login_failures[client_ip] = hist

    def clear_login_failures(self, client_ip: str) -> None:
        with self.lock:
            self._login_failures.pop(client_ip, None)

    def do_radar_refresh(self, allow_cache: bool = False) -> dict[str, Any] | None:
        with self.lock:
            rcfg = copy.deepcopy(self.configs.get("radar"))
        radar = _build_radar_safe(rcfg, allow_cache=allow_cache, use_mock=self.use_mock)
        with self.lock:
            if isinstance(self.board, dict):
                self.board["radar"] = radar
        return radar

    def do_full_refresh(self, allow_cache: bool | None = None) -> dict[str, Any]:
        ac = self.allow_cache if allow_cache is None else allow_cache
        with self.lock:
            configs_snap = copy.deepcopy(self.configs)
            astate_snap = copy.deepcopy(self.alert_state)
        board, alert_res = run_full_pipeline(configs_snap, astate_snap, allow_cache=ac, use_mock=self.use_mock)
        with self.lock:
            self.board = board
            if isinstance(alert_res, dict) and isinstance(alert_res.get("nextAlertState"), dict):
                self.alert_state = alert_res["nextAlertState"]
                save_alert_state(self.state_dir, self.alert_state)
            self.last_full_refresh_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            return self.board

    def can_auto_full_refresh(self) -> tuple[bool, str]:
        today = dt.date.today().isoformat()
        if self.auto_refresh_day != today:
            self.auto_refresh_day = today
            self.auto_refresh_count_today = 0
        if self.auto_refresh_count_today >= 1:
            return False, "daily_cap_1_reached"
        if self.last_auto_refresh_mono > 0 and (time.monotonic() - self.last_auto_refresh_mono) < 300.0:
            return False, "cooldown_300s_active"
        return True, "allowed"

    def do_quote_poll(self) -> dict[str, Any]:
        with self.lock:
            prev_board = copy.deepcopy(self.board) if self.board else None
            configs_snap = copy.deepcopy(self.configs)
            astate_snap = copy.deepcopy(self.alert_state)
        board, alert_res = run_fast_quote_pipeline(
            prev_board, configs_snap, astate_snap, allow_cache=False, use_mock=self.use_mock
        )
        need_full = bool(isinstance(alert_res, dict) and alert_res.get("needsFullRefresh"))
        reason = alert_res.get("fullRefreshReason") if isinstance(alert_res, dict) else None

        with self.lock:
            self.board = board
            if isinstance(alert_res, dict) and isinstance(alert_res.get("nextAlertState"), dict):
                self.alert_state = alert_res["nextAlertState"]
                save_alert_state(self.state_dir, self.alert_state)
            self.last_quote_poll_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            if need_full:
                allowed, lock_msg = self.can_auto_full_refresh()
                if allowed:
                    self.auto_refresh_count_today += 1
                    self.last_auto_refresh_mono = time.monotonic()
                    self.last_auto_refresh_reason = str(reason or "auto_trigger")
                    print(f"[watchboard] needsFullRefresh triggered ({self.last_auto_refresh_reason}) -> running full refresh")
                    # Release lock during network fetch via recursive call outside lock below
                else:
                    need_full = False
                    print(f"[watchboard] needsFullRefresh suppressed by lock ({lock_msg}, reason={reason})")

        if need_full:
            return self.do_full_refresh(allow_cache=True)
        return self.board

    def get_ui_payload(self, for_export: bool = False, redact_override: bool | None = None) -> dict[str, Any]:
        with self.lock:
            redact_flag = self.redact if redact_override is None else redact_override
            runtime = {
                "mode": "static" if for_export else "server",
                "siteMode": False,
                "apiBase": "",
                "apiToken": "" if for_export else self.api_token,
                "pollIntervalSec": int((self.configs.get("settings") or {}).get("pollIntervalSec") or 30),
                "redacted": bool(redact_flag),
                "authEnabled": False if for_export else bool(self.auth_enabled),
            }
            return prepare_payload_for_ui(self.board, self.configs, runtime, redact=redact_flag)

    def start_background_poller(self) -> threading.Thread:
        def _loop() -> None:
            while not self.stop_event.is_set():
                with self.lock:
                    base_sec = int((self.configs.get("settings") or {}).get("pollIntervalSec") or 30)
                    sessions = (self.board.get("meta") or {}).get("sessions") or {}
                    any_active = any(
                        isinstance(s, dict) and s.get("state") in ("TRADING", "OPEN", "PRE", "POST")
                        for s in sessions.values()
                    )
                wait_sec = max(10, min(300, base_sec if any_active else max(base_sec * 4, 180)))
                if self.stop_event.wait(wait_sec):
                    break
                try:
                    self.do_quote_poll()
                except Exception as exc:
                    print(f"[watchboard] background poll error: {exc}", file=sys.stderr)

        th = threading.Thread(target=_loop, name="wb-poller", daemon=True)
        th.start()
        return th


class ThreadingWatchboardServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_request_handler(srv_state: WatchboardServerState):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass  # keep console clean

        def _send_common_headers(self, content_type: str, length: int) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")

        def _send_json(self, code: int, obj: Any, extra_headers: list[tuple[str, str]] | None = None) -> None:
            body = json.dumps(sanitize_json_values(obj), ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self._send_common_headers("application/json; charset=utf-8", len(body))
            for hk, hv in (extra_headers or []):
                self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body)

        def _send_html(
            self,
            code: int,
            html: str,
            download_name: str | None = None,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            body = html.encode("utf-8")
            self.send_response(code)
            self._send_common_headers("text/html; charset=utf-8", len(body))
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            for hk, hv in (extra_headers or []):
                self.send_header(hk, hv)
            self.end_headers()
            self.wfile.write(body)

        def _client_ip(self) -> str:
            xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if xff:
                return xff
            return str(self.client_address[0] if self.client_address else "unknown")

        def _is_https_request(self) -> bool:
            return (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

        def _is_session_authenticated(self) -> bool:
            if not srv_state.auth_enabled:
                return True
            raw_cookie = self.headers.get("Cookie") or ""
            if not raw_cookie:
                return False
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(raw_cookie)
            except Exception:
                return False
            morsel = jar.get(AUTH_COOKIE_NAME)
            return srv_state.verify_session_cookie_value(morsel.value if morsel else None)

        def _check_origin_same_host(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return True
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:"):
                return True
            if srv_state.bind_host != "127.0.0.1":
                req_host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").strip().lower()
                parsed_o = urllib.parse.urlparse(origin)
                o_host = (parsed_o.netloc or "").strip().lower()
                if req_host and o_host and (o_host == req_host or o_host.split(":")[0] == req_host.split(":")[0]):
                    return True
            return False

        def _check_write_auth(self) -> bool:
            if srv_state.auth_enabled and not self._is_session_authenticated():
                self._send_json(401, {"ok": False, "error": "auth_required"})
                return False
            token = self.headers.get("X-WB-Token") or ""
            if not token or not secrets.compare_digest(token, srv_state.api_token):
                self._send_json(403, {"ok": False, "error": "forbidden_invalid_or_missing_token"})
                return False
            if not self._check_origin_same_host():
                self._send_json(403, {"ok": False, "error": "forbidden_origin"})
                return False
            return True

        def _read_json_body(self) -> Any:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                return None
            if length <= 0:
                return {}
            if length > 2 * 1024 * 1024:
                raise ValueError("payload_too_large")
            raw = self.rfile.read(length)
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "application/x-www-form-urlencoded" in ctype:
                qs_d = urllib.parse.parse_qs(raw.decode("utf-8", errors="replace"))
                return {k: v[0] if isinstance(v, list) and v else "" for k, v in qs_d.items()}
            return json.loads(raw.decode("utf-8-sig"))

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/api/health":
                with srv_state.lock:
                    if srv_state.auth_enabled and not self._is_session_authenticated():
                        self._send_json(200, {"ok": True, "mode": "server", "authEnabled": True, "authenticated": False})
                        return
                    allowed, lock_state = srv_state.can_auto_full_refresh()
                    self._send_json(200, {
                        "ok": True,
                        "mode": "server",
                        "bindHost": srv_state.bind_host,
                        "authEnabled": srv_state.auth_enabled,
                        "mock": srv_state.use_mock,
                        "lastFullRefreshUtc": srv_state.last_full_refresh_utc,
                        "lastQuotePollUtc": srv_state.last_quote_poll_utc,
                        "autoFullRefreshCountToday": srv_state.auto_refresh_count_today,
                        "autoFullRefreshLockState": lock_state,
                        "autoFullRefreshAllowed": allowed,
                    })
                return

            if path == "/logout":
                clear_cookie = f"{AUTH_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Set-Cookie", clear_cookie)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path in ("/", "/index.html", "/login"):
                if srv_state.auth_enabled and not self._is_session_authenticated():
                    host_hdr = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "HKFUBASE").split(":")[0]
                    self._send_html(200, render_luci_login_html(host_hdr.upper() if "hkfubase" in host_hdr.lower() else "HKFUBASE"))
                    return
                payload = srv_state.get_ui_payload(for_export=False)
                self._send_html(200, build_html_document(payload))
                return

            if srv_state.auth_enabled and not self._is_session_authenticated():
                self._send_json(401, {"ok": False, "error": "auth_required"})
                return

            if path == "/api/board":
                scope = qs.get("scope", ["full"])[0].lower()
                if scope == "quotes":
                    if qs.get("live", ["0"])[0] == "1":
                        try:
                            srv_state.do_quote_poll()
                        except Exception as exc:
                            self._send_json(500, {"ok": False, "error": str(exc)})
                            return
                    payload = srv_state.get_ui_payload(for_export=False)
                    self._send_json(200, {"ok": True, "scope": "quotes", "board": payload["board"]})
                    return
                payload = srv_state.get_ui_payload(for_export=False)
                self._send_json(200, {"ok": True, "scope": "full", "board": payload["board"], "config": payload["config"]})
                return

            if path == "/api/quotes":
                if qs.get("live", ["0"])[0] == "1":
                    try:
                        srv_state.do_quote_poll()
                    except Exception as exc:
                        self._send_json(500, {"ok": False, "error": str(exc)})
                        return
                payload = srv_state.get_ui_payload(for_export=False)
                self._send_json(200, {"ok": True, "board": payload["board"]})
                return

            if path == "/api/kline":
                sym = normalize_symbol(qs.get("symbol", [""])[0])
                years = int(qs.get("years", ["10"])[0] or 10)
                if not sym:
                    self._send_json(400, {"ok": False, "error": "missing_symbol"})
                    return
                if srv_state.use_mock:
                    bars = _generate_mock_kline(sym, 100.0, num_days=max(250, years * 250))
                    self._send_json(200, {"ok": True, "symbol": sym, "bars": bars})
                    return
                try:
                    import data_layer  # type: ignore
                    res = data_layer.fetch_kline_single(sym, srv_state.configs["settings"], years=years, allow_cache=True)
                    bars = res.get("bars") or res.get("klines") or []
                    self._send_json(200, {"ok": True, "symbol": sym, "bars": bars, "meta": res.get("klineMeta")})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/api/resolve":
                q = qs.get("q", [""])[0].strip()
                if not q:
                    self._send_json(400, {"ok": False, "error": "missing_query"})
                    return
                if srv_state.use_mock:
                    self._send_json(200, {"ok": True, "symbol": normalize_symbol(q)})
                    return
                try:
                    import data_layer  # type: ignore
                    info = data_layer.resolve_symbol(q, srv_state.configs["settings"], allow_network=True)
                    self._send_json(200, {"ok": True, "result": info})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/api/export/snapshot":
                redact_flag = qs.get("redact", ["1"])[0] != "0"
                payload = srv_state.get_ui_payload(for_export=True, redact_override=redact_flag)
                fname = "watchboard_redacted.html" if redact_flag else "watchboard_snapshot.html"
                self._send_html(200, build_html_document(payload), download_name=fname)
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/auth/login":
                if not self._check_origin_same_host():
                    self._send_json(403, {"ok": False, "error": "forbidden_origin"})
                    return
                if not srv_state.auth_enabled:
                    self._send_json(200, {"ok": True, "authEnabled": False})
                    return
                ip = self._client_ip()
                if not srv_state.check_login_rate_limit(ip):
                    self._send_json(429, {"ok": False, "error": "too_many_attempts"})
                    return
                try:
                    body = self._read_json_body()
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": f"invalid_body: {exc}"})
                    return
                supplied = str((body or {}).get("password") or "")
                if supplied and hmac.compare_digest(supplied, srv_state.auth_password):
                    srv_state.clear_login_failures(ip)
                    cval = srv_state.create_session_cookie_value()
                    cookie_hdr = f"{AUTH_COOKIE_NAME}={cval}; HttpOnly; SameSite=Lax; Path=/; Max-Age={AUTH_COOKIE_TTL_SEC}"
                    if self._is_https_request():
                        cookie_hdr += "; Secure"
                    self._send_json(200, {"ok": True}, extra_headers=[("Set-Cookie", cookie_hdr)])
                else:
                    srv_state.record_login_failure(ip)
                    self._send_json(401, {"ok": False, "error": "invalid_password"})
                return

            if path == "/api/auth/logout":
                if not self._check_write_auth():
                    return
                clear_cookie = f"{AUTH_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                self._send_json(200, {"ok": True}, extra_headers=[("Set-Cookie", clear_cookie)])
                return

            if not self._check_write_auth():
                return

            try:
                body = self._read_json_body()
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"invalid_json: {exc}"})
                return

            if path == "/api/radar/refresh":
                no_cache = bool((body or {}).get("noCache", True))
                try:
                    radar = srv_state.do_radar_refresh(allow_cache=not no_cache)
                    self._send_json(200, {"ok": True, "radar": radar})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/api/refresh":
                mode = str((body or {}).get("mode") or "full")
                no_cache = bool((body or {}).get("noCache", False))
                try:
                    if mode == "quotes":
                        srv_state.do_quote_poll()
                    else:
                        srv_state.do_full_refresh(allow_cache=not no_cache)
                    payload = srv_state.get_ui_payload(for_export=False)
                    self._send_json(200, {"ok": True, "board": payload["board"], "config": payload["config"]})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path in ("/api/config/watchlist", "/api/config/portfolio", "/api/config/alerts", "/api/config/settings"):
                cfg_name = path.rsplit("/", 1)[-1]
                if not isinstance(body, dict):
                    self._send_json(400, {"ok": False, "error": "config_must_be_object"})
                    return
                body["schemaVersion"] = 2
                # Normalize symbols before saving
                if cfg_name == "watchlist":
                    for it in body.get("items") or []:
                        if isinstance(it, dict) and it.get("symbol"):
                            it["symbol"] = normalize_symbol(str(it["symbol"]))
                elif cfg_name == "portfolio":
                    for pos in body.get("positions") or []:
                        if isinstance(pos, dict) and pos.get("symbol"):
                            pos["symbol"] = normalize_symbol(str(pos["symbol"]))
                elif cfg_name == "alerts":
                    for r in body.get("rules") or []:
                        if isinstance(r, dict) and r.get("symbol"):
                            r["symbol"] = normalize_symbol(str(r["symbol"]))

                with srv_state.lock:
                    atomic_write_json(srv_state.config_dir / f"{cfg_name}.json", body, keep_backups=5)
                    srv_state.configs[cfg_name] = body

                try:
                    srv_state.do_full_refresh(allow_cache=True)
                    payload = srv_state.get_ui_payload(for_export=False)
                    self._send_json(200, {"ok": True, "board": payload["board"], "config": payload["config"]})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/api/alerts/ack":
                with srv_state.lock:
                    if isinstance(srv_state.board.get("alerts"), dict):
                        srv_state.board["alerts"]["newlyTriggered"] = []
                    srv_state.alert_state["lastAckUtc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    save_alert_state(srv_state.state_dir, srv_state.alert_state)
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_PUT(self) -> None:
            self.do_POST()

        def do_DELETE(self) -> None:
            if not self._check_write_auth():
                return
            self._send_json(405, {"ok": False, "error": "method_not_allowed"})

        def do_PATCH(self) -> None:
            if not self._check_write_auth():
                return
            self._send_json(405, {"ok": False, "error": "method_not_allowed"})

    return Handler


def run_server(
    config_dir: Path,
    state_dir: Path,
    host: str = "127.0.0.1",
    port: int | None = None,
    no_browser: bool = False,
    allow_cache: bool = True,
    redact: bool = False,
    use_mock: bool = False,
) -> None:
    bind_host = str(host or "127.0.0.1").strip()
    srv_state = WatchboardServerState(
        config_dir=config_dir,
        state_dir=state_dir,
        use_mock=use_mock,
        allow_cache=allow_cache,
        redact=redact,
        bind_host=bind_host,
    )
    print("[watchboard] Initializing board data...")
    srv_state.do_full_refresh(allow_cache=allow_cache)
    srv_state.start_background_poller()

    bind_port = int(port or (srv_state.configs.get("settings") or {}).get("serverPort") or 8765)
    server = ThreadingWatchboardServer((bind_host, bind_port), make_request_handler(srv_state))
    display_host = "127.0.0.1" if bind_host in ("0.0.0.0", "::", "") else bind_host
    url = f"http://{display_host}:{bind_port}/"
    print(f"[watchboard] Server listening on http://{bind_host}:{bind_port}/ (open: {url})")
    if srv_state.auth_enabled:
        print("[watchboard] Public web password authentication ENABLED (HMAC-SHA256 HttpOnly cookie + X-WB-Token)")
    else:
        print("[watchboard] Write endpoints protected by per-session X-WB-Token (press Ctrl+C to stop)")
        if bind_host not in ("127.0.0.1", "localhost"):
            print("[watchboard] WARNING: Binding non-loopback host without WB_ACCESS_PASSWORD! Set WB_ACCESS_PASSWORD for public access.")

    auto_open = bool((srv_state.configs.get("settings") or {}).get("autoOpenBrowser", True))
    if auto_open and not no_browser and bind_host in ("127.0.0.1", "localhost"):
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[watchboard] Shutting down local server...")
    finally:
        srv_state.stop_event.set()
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# 8. CLI Entry Point
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="A/HK/US Three-Market Quant Research Watchboard v2 (Static Snapshot & Local Server)"
    )
    parser.add_argument("--serve", action="store_true", help="Start interactive web server (default 127.0.0.1)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind host for --serve (default 127.0.0.1; use 0.0.0.0 for Docker/LAN)")
    parser.add_argument("--port", type=int, default=None, help="Override server port (default from settings.json)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser in --serve mode")
    parser.add_argument("--no-cache", action="store_true", help="Bypass local cache and fetch fresh live data")
    parser.add_argument("--redact-portfolio", action="store_true", help="Strip portfolio & all 6 portfolioOnly locations for safe sharing")
    parser.add_argument("--build-site", action="store_true", help="Build static website directory (auto-redacted by default) with CNAME/robots.txt/_headers")
    parser.add_argument("--site-dir", type=str, default=str(DEFAULT_SITE_DIR), help="Output directory for --build-site (default site/)")
    parser.add_argument("--cname", type=str, default="stock.hkfubase.com", help="Custom domain written to site/CNAME (default stock.hkfubase.com)")
    parser.add_argument("--include-portfolio", action="store_true", help="Opt-in: keep portfolio data in --build-site (NOT recommended for public sites)")
    parser.add_argument("--package", action="store_true", help="Build clean Windows distribution zip in dist/")
    parser.add_argument("--package-out", type=str, default=str(DEFAULT_DIST_DIR / "stock_watchboard_v2_win.zip"), help="Output path for --package zip")
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT_DIR / "watchboard.html"), help="Output path for static HTML snapshot")
    parser.add_argument("--config-dir", type=str, default=str(DEFAULT_CONFIG_DIR), help="Config directory path")
    parser.add_argument("--state-dir", type=str, default=str(DEFAULT_STATE_DIR), help="State directory path")
    parser.add_argument("--mock", action="store_true", help="Use deterministic contract-v2 mock data (offline verification)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_dir = Path(args.config_dir)
    state_dir = Path(args.state_dir)

    if args.package:
        build_package_zip(Path(args.package_out))
        return 0

    if args.serve:
        run_server(
            config_dir=config_dir,
            state_dir=state_dir,
            host=args.host,
            port=args.port,
            no_browser=args.no_browser,
            allow_cache=not args.no_cache,
            redact=args.redact_portfolio,
            use_mock=args.mock,
        )
        return 0

    # Static Snapshot / Static Website Generation Mode
    configs = load_all_configs(config_dir)
    alert_state = load_alert_state(state_dir)
    board, alert_res = run_full_pipeline(
        configs,
        alert_state,
        allow_cache=not args.no_cache,
        use_mock=args.mock,
    )
    if isinstance(alert_res, dict) and isinstance(alert_res.get("nextAlertState"), dict):
        save_alert_state(state_dir, alert_res["nextAlertState"])

    if args.build_site:
        build_static_site(
            board,
            configs,
            site_dir=Path(args.site_dir),
            cname=args.cname,
            include_portfolio=bool(args.include_portfolio) and not bool(args.redact_portfolio),
        )
        return 0

    runtime = {
        "mode": "static",
        "siteMode": False,
        "apiBase": "",
        "apiToken": "",
        "pollIntervalSec": int((configs.get("settings") or {}).get("pollIntervalSec") or 30),
        "redacted": bool(args.redact_portfolio),
        "authEnabled": False,
    }
    payload = prepare_payload_for_ui(board, configs, runtime, redact=args.redact_portfolio)
    html = build_html_document(payload)

    out_path = Path(args.output)
    atomic_write_text(out_path, html)
    size_bytes = out_path.stat().st_size
    print(f"[watchboard] Static snapshot built: {out_path} ({size_bytes:,} bytes, redacted={args.redact_portfolio})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
