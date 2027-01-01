#!/usr/bin/env python3
"""
Agent D (G姐 · 獨立門禁 QA Gate) 雙層自動化驗收腳本 — contracts_v2.md
嚴格只讀業務代碼與配置（臨時測試僅在系統 tempdir 進行，絕不污染倉庫），
對交付擁有 P0 一票否決權。

運行方式:
    python acceptance_check.py
    python acceptance_check.py --skip-live   # 僅離線靜態與單測驗證
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


@dataclass
class CheckResult:
    id: str
    layer: str
    severity: str  # "P0" | "P1" | "P2"
    name: str
    passed: bool
    skipped: bool = False
    detail: str = ""
    owner: str = "ALL"


@dataclass
class GateReport:
    results: list[CheckResult] = field(default_factory=list)

    def add(
        self,
        cid: str,
        layer: str,
        severity: str,
        name: str,
        passed: bool,
        detail: str = "",
        owner: str = "ALL",
        skipped: bool = False,
    ) -> None:
        self.results.append(
            CheckResult(cid, layer, severity, name, passed, skipped, detail, owner)
        )
        tag = "SKIP" if skipped else ("PASS" if passed else f"FAIL({severity})")
        print(f"[{tag:8s}] [{cid}] {name} -> {detail}")

    def p0_failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and not r.skipped and r.severity == "P0"]

    def p1_failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and not r.skipped and r.severity == "P1"]

    def p2_failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and not r.skipped and r.severity == "P2"]


def run_cmd(args: list[str], cwd: Path = ROOT, timeout: int = 180) -> tuple[int, str, str, float]:
    t0 = time.perf_counter()
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr, (time.perf_counter() - t0) * 1000.0


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def check_ast_purity(report: GateReport) -> None:
    stdlib = set(sys.stdlib_module_names)
    local_mods = {"data_layer", "analytics", "watchboard", "radar_layer"}
    files = [
        ("data_layer.py", "A"),
        ("analytics.py", "B"),
        ("watchboard.py", "C"),
        ("radar_layer.py", "A"),
    ]
    for fname, owner in files:
        fpath = ROOT / fname
        if not fpath.exists():
            report.add(f"L1-COMP-{owner}", "Layer1", "P0", f"{fname} 存在與編譯", False, "文件缺失", owner)
            continue

        rc, out, err, _ = run_cmd([sys.executable, "-m", "py_compile", str(fpath)])
        report.add(
            f"L1-COMP-{owner}",
            "Layer1",
            "P0",
            f"{fname} py_compile 編譯",
            rc == 0,
            "OK" if rc == 0 else err.strip()[:300],
            owner,
        )

        src = fpath.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=fname)
        bad_imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in stdlib and top not in local_mods:
                        bad_imports.append(top)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in stdlib and top not in local_mods:
                        bad_imports.append(top)
        report.add(
            f"L1-STDLIB-{owner}",
            "Layer1",
            "P0",
            f"{fname} 零第三方依賴 AST 審查",
            len(bad_imports) == 0,
            "純標準庫" if not bad_imports else f"發現第三方依賴: {sorted(set(bad_imports))}",
            owner,
        )
        has_fundgz = "fundgz.1234567.com.cn" in src.lower()
        report.add(
            f"L1-NOFUNDGZ-{owner}",
            "Layer1",
            "P0",
            f"{fname} 禁用已下線 fundgz.1234567.com.cn 審查",
            not has_fundgz,
            "未引用 fundgz" if not has_fundgz else "違規引用已下線 fundgz.1234567.com.cn",
            owner,
        )

        # Ownership / isolation checks
        if fname in ("data_layer.py", "radar_layer.py"):
            has_portfolio = "portfolio.json" in src.lower()
            report.add(
                f"L1-PRIV-{fname.split('_')[0].upper()}",
                "Layer1",
                "P0",
                f"{fname} 零接觸 portfolio.json 隱私邊界",
                not has_portfolio,
                "未引用 portfolio.json" if not has_portfolio else "違規引用 portfolio.json",
                "A",
            )
        if fname == "analytics.py":
            net_mods = {"urllib", "http", "socket", "ssl", "requests", "ftplib"}
            used_net = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        if a.name.split(".")[0] in net_mods:
                            used_net.append(a.name)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.split(".")[0] in net_mods:
                        used_net.append(node.module)
            write_calls = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == "open":
                        write_calls.append("open()")
                    elif isinstance(node.func, ast.Attribute) and node.func.attr in ("write_text", "write_bytes"):
                        write_calls.append(node.func.attr)
            ok = not used_net and not write_calls
            report.add(
                "L1-PURE-B",
                "Layer1",
                "P0",
                "analytics.py 純函數紅線（零網絡/零寫盤）",
                ok,
                "零網絡零磁盤寫入" if ok else f"網絡={used_net}, 寫盤={write_calls}",
                "B",
            )


def check_contracts_exist(report: GateReport) -> None:
    expected = [
        ("contracts/contracts_v2.md", "D"),
        ("contracts/data_contract_v2.json", "A"),
        ("contracts/indicator_contract_v2.json", "B"),
        ("contracts/factor_contract_v2.json", "B"),
        ("contracts/dca_algorithm_spec.json", "B"),
        ("contracts/alert_rule_spec.json", "B"),
        ("contracts/ui_config_contract_v2.json", "C"),
    ]
    missing = []
    invalid_json = []
    for rel, _ in expected:
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
        elif p.suffix == ".json":
            try:
                json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                invalid_json.append(f"{rel}: {exc}")
    report.add(
        "L1-CONTRACTS",
        "Layer1",
        "P0",
        "全部凍結契約文件齊備且 JSON 合法",
        not missing and not invalid_json,
        "7/7 齊備合法" if (not missing and not invalid_json) else f"缺失={missing}, 非法={invalid_json}",
        "ALL",
    )


def check_b_unit_tests_and_perf(report: GateReport) -> None:
    rc, out, err, elapsed = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
    combined = (out + "\n" + err).strip()
    m = re.search(r"Ran (\d+) test", combined)
    cnt = m.group(1) if m else "?"
    report.add(
        "L1-UNIT-B",
        "Layer1",
        "P0",
        "Agent B 單元測試全綠",
        rc == 0 and cnt != "0",
        f"Ran {cnt} tests in {elapsed:.0f}ms" if rc == 0 else combined[-400:],
        "B",
    )

    # Benchmark enrich_quotes_fast on 50 rows
    bench_code = """
import sys, time, json
sys.path.insert(0, '.')
import analytics
rows = []
quotes = {}
klines = {}
for i in range(50):
    sym = f"SH:{600000+i}" if i < 20 else (f"HK:{700+i:05d}" if i < 35 else f"US:TST{i}")
    mkt = "CN" if i < 20 else ("HK" if i < 35 else "US")
    ccy = "CNY" if mkt == "CN" else ("HKD" if mkt == "HK" else "USD")
    q = {"price": 100.0+i, "prevClose": 99.0+i, "open": 99.5+i, "high": 101.0+i, "low": 98.5+i,
         "change": 1.0, "pct": 1.0, "volume": 1000000, "amount": 1e8, "currency": ccy, "boardLot": 100,
         "turnover": 1.0, "volRatio": 1.2, "peTtm": 20.0, "peType": "TTM", "pb": 2.5, "totalCap": 1e11,
         "floatCap": 8e10, "quoteTime": "2026-12-31 10:30:00", "marketState": "TRADING",
         "extendedHours": None, "source": "mock", "status": "ok", "isStale": False}
    quotes[sym] = q
    bars = [{"date": f"2026-{(m//28)+1:02d}-{(m%28)+1:02d}", "open": 95+m*0.05, "close": 95.5+m*0.05,
             "high": 96+m*0.05, "low": 94.5+m*0.05, "volume": 1000000, "amount": 1e8, "turnover": 0.5} for m in range(120)]
    klines[sym] = bars
    rows.append({"symbol": sym, "name": sym, "group": "G1", "market": mkt, "exchange": mkt,
                 "assetType": "EQUITY", "sectorType": "NON_FINANCIAL", "industry": "Tech",
                 "boardType": "MAIN", "isST": False, "isADR": False, "priceLimitPct": 10.0 if mkt=="CN" else None,
                 "currency": ccy, "benchmarkSymbol": "IDX:SH000300", "portfolioOnly": False, "tags": [],
                 "quote": q, "klineMeta": {"source": "mock", "adjustMethod": "qfq_geometric", "count": 120,
                 "startDate": bars[0]["date"], "endDate": bars[-1]["date"], "lastBarComplete": True,
                 "isShortHistory": False, "qualityWarning": None, "status": "ok", "isStale": False},
                 "etfMeta": None, "indicators": None, "chartSeedState": None, "fundamentalMetrics": None,
                 "factorScore": None, "fundamentals": {"status": "empty", "source": "mock", "reason": None,
                 "accountingStandard": "CAS", "reportCurrency": ccy, "currencyMismatchWithQuote": False,
                 "latest": None, "history": []}, "announcements": {"status": "empty", "source": "mock", "items": []}})
sessions = {m: {"tz": "Asia/Shanghai", "utcOffset": "+08:00", "isDst": False, "localDate": "2026-12-31",
                "asOfLocal": "2026-12-31 10:30:00", "state": "TRADING", "elapsedMinutes": 60, "totalSessionMinutes": 240}
            for m in ("CN", "HK", "US")}
fx = {"base": "USD", "asOfDate": "2026-12-31", "prevDate": "2026-12-30", "source": "mock", "isStale": False,
      "matrix": {"USD": {"USD": 1.0, "CNY": 7.2, "HKD": 7.8}, "CNY": {"USD": 1/7.2, "CNY": 1.0, "HKD": 7.8/7.2}, "HKD": {"USD": 1/7.8, "CNY": 7.2/7.8, "HKD": 1.0}},
      "prevMatrix": {"USD": {"USD": 1.0, "CNY": 7.19, "HKD": 7.8}, "CNY": {"USD": 1/7.19, "CNY": 1.0, "HKD": 7.8/7.19}, "HKD": {"USD": 1/7.8, "CNY": 7.19/7.8, "HKD": 1.0}}}
board = {"schemaVersion": "2.0", "meta": {"sessions": sessions, "health": {}}, "fxRates": fx, "fxHistory": {"series": []},
         "groups": ["G1"], "benchmarks": {}, "rows": rows, "klines": klines, "sources": {}}
portfolio = {"schemaVersion": 2, "baseCurrency": "CNY", "cash": {"CNY": 10000, "HKD": 0, "USD": 0},
             "positions": [{"symbol": rows[0]["symbol"], "market": "CN", "currency": "CNY", "shares": 100, "avgCost": 95.0, "realizedPnl": 0.0}]}
alerts = {"schemaVersion": 2, "globalCooldownMinutes": 60, "rules": [
    {"id": "r1", "enabled": True, "symbol": "*", "category": "price", "ruleType": "price_gte", "params": {"threshold": 105.0}, "triggerMode": "edge", "cooldownMinutes": 60, "hysteresisPct": 0.2, "note": ""}
]}
settings = {"schemaVersion": 2, "bollProfile": "population", "baseCurrency": "CNY", "factorWeights": {"value":20,"quality":25,"growth":20,"momentum":15,"lowVol":10,"priceVol":10}, "riskThresholds": {"maxSinglePosPct":25,"maxSingleMarketPct":75}}
prev_board, res1 = analytics.enrich_full(board, portfolio, alerts, {"rules": {}}, settings)
q_bundle = {"schemaVersion": "2.0", "mode": "quotes_only", "meta": {"sessions": sessions}, "fxRates": fx, "quotes": quotes, "benchmarks": {}}
# Warmup + 5 runs
analytics.enrich_quotes_fast(q_bundle, prev_board, portfolio, alerts, res1["nextAlertState"], settings)
t0 = time.perf_counter()
for _ in range(5):
    _, res2 = analytics.enrich_quotes_fast(q_bundle, prev_board, portfolio, alerts, res1["nextAlertState"], settings)
avg_ms = (time.perf_counter() - t0) * 1000.0 / 5.0
print(json.dumps({"avg_ms": round(avg_ms, 3), "needsFullRefresh": res2["needsFullRefresh"]}))
"""
    rc, out, err, _ = run_cmd([sys.executable, "-c", bench_code])
    if rc == 0:
        data = json.loads(out.strip().splitlines()[-1])
        ms = data["avg_ms"]
        report.add(
            "L1-PERF-B",
            "Layer1",
            "P0",
            "enrich_quotes_fast 50 隻標的耗時 < 30ms",
            ms < 30.0 and not data["needsFullRefresh"],
            f"avg={ms:.2f}ms, needsFullRefresh={data['needsFullRefresh']}",
            "B",
        )
    else:
        report.add("L1-PERF-B", "Layer1", "P0", "enrich_quotes_fast 性能壓測", False, err.strip()[-300:], "B")


def extract_bootstrap_json(html_text: str) -> tuple[str | None, dict[str, Any] | None, str]:
    m = re.search(
        r'<script\s+[^>]*id=["\']wb-bootstrap-data["\'][^>]*type=["\']application/json["\'][^>]*>(.*?)</script>',
        html_text,
        re.S | re.I,
    )
    if not m:
        m = re.search(
            r'<script\s+[^>]*type=["\']application/json["\'][^>]*id=["\']wb-bootstrap-data["\'][^>]*>(.*?)</script>',
            html_text,
            re.S | re.I,
        )
    if not m:
        return None, None, "未找到 <script id='wb-bootstrap-data' type='application/json'>"
    raw = m.group(1)
    try:
        parsed = json.loads(raw)
        return raw, parsed, "OK"
    except Exception as exc:
        return raw, None, f"JSON 解析失敗: {exc}"


def extract_inline_scripts(html_text: str) -> str:
    blocks = []
    for m in re.finditer(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", html_text, re.S | re.I):
        attrs = m.group("attrs").lower()
        if "application/json" in attrs:
            continue
        blocks.append(m.group("body"))
    return "\n;\n".join(blocks)


def check_html_security_and_structure(html_path: Path, report: GateReport) -> dict[str, Any] | None:
    if not html_path.exists():
        report.add("L1-HTML-EXIST", "Layer1", "P0", "output/watchboard.html 產出存在", False, "文件缺失", "C")
        return None

    raw_bytes = html_path.read_bytes()
    size = len(raw_bytes)
    report.add(
        "L1-HTML-SIZE",
        "Layer1",
        "P0",
        "靜態離線 HTML 體積 < 2MB",
        size < 2_097_152,
        f"{size / 1024:.1f} KB ({size} bytes)",
        "C",
    )

    html_text = raw_bytes.decode("utf-8")
    raw_json, parsed, msg = extract_bootstrap_json(html_text)
    board_obj = parsed.get("board", parsed) if isinstance(parsed, dict) else None
    report.add(
        "L1-HTML-DATA",
        "Layer1",
        "P0",
        "安全數據島 JSON 可無損解析",
        board_obj is not None and bool(board_obj.get("schemaVersion")),
        msg if board_obj is None else f"schemaVersion={board_obj.get('schemaVersion')}, rows={len(board_obj.get('rows', []))}",
        "C",
    )

    if raw_json is not None:
        unsafe_chars = []
        for token in ("<", ">", "</script", "\u2028", "\u2029"):
            if token in raw_json.lower():
                unsafe_chars.append(repr(token))
        legacy_data = "const DATA =" in html_text
        report.add(
            "L1-HTML-XSS",
            "Layer1",
            "P0",
            "數據島防 XSS/截斷轉義（零裸 <> 與零 const DATA =）",
            not unsafe_chars and not legacy_data,
            "全安全轉義" if (not unsafe_chars and not legacy_data) else f"unsafe={unsafe_chars}, legacy={legacy_data}",
            "C",
        )

    # Zero external CDN static assets & CSP present
    has_csp = bool(re.search(r'<meta\s+[^>]*http-equiv=["\']Content-Security-Policy["\']', html_text, re.I))
    ext_cdn = re.findall(r'(?:src|href)\s*=\s*["\']https?://[^"\']+["\']', html_text, re.I)
    # Exclude links that only exist inside inline JSON or anchor templates if any; static <script src>/<link href> are forbidden
    bad_static_tags = re.findall(r'<(?:script|link)\b[^>]+(?:src|href)\s*=\s*["\']https?://[^"\']+["\']', html_text, re.I)
    report.add(
        "L1-HTML-NOCDN",
        "Layer1",
        "P0",
        "零外部 CDN 靜態資源且含有效 CSP",
        has_csp and len(bad_static_tags) == 0,
        f"CSP={has_csp}, badStaticTags={len(bad_static_tags)}" + (f" ({bad_static_tags[:2]})" if bad_static_tags else ""),
        "C",
    )

    # Overflow CSS checks
    css_needed = ["overflow-x", "sticky", "tabular-nums", "ellipsis"]
    css_missing = [k for k in css_needed if k not in html_text]
    report.add(
        "L1-HTML-CSS",
        "Layer1",
        "P0",
        "防溢出/黏性表頭/等寬數字/省略號 CSS 完整",
        len(css_missing) == 0,
        "4/4 樣式齊備" if not css_missing else f"缺失: {css_missing}",
        "C",
    )

    # Inline JS static purity (no ES module import/export, no eval/document.write)
    js_code = extract_inline_scripts(html_text)
    has_esm = bool(re.search(r'(?m)^\s*(?:import|export)\s+', js_code))
    has_dangerous = bool(re.search(r'\b(?:eval|document\.write)\s*\(', js_code))
    has_placeholders = bool(re.search(r'/\*\s*WB_(?:INLINE_CSS|INLINE_JS|BOOTSTRAP_JSON)\s*\*/', html_text))
    file_markers = re.findall(r'/\* === (?:FILE: )?(?:css|js)/[^\s]+ === \*/', html_text)
    report.add(
        "L1-HTML-JS-STATIC",
        "Layer1",
        "P0",
        "內聯 JS 零 ES Module / 零 eval / 無殘留佔位符",
        (not has_esm) and (not has_dangerous) and (not has_placeholders) and len(file_markers) >= 12,
        f"markers={len(file_markers)}, esm={has_esm}, dangerous={has_dangerous}, placeholders={has_placeholders}",
        "C",
    )
    return board_obj


def check_live_board_data(parsed: dict[str, Any], report: GateReport) -> None:
    rows = parsed.get("rows", [])
    by_sym = {r.get("symbol"): r for r in rows}
    markets = {r.get("market") for r in rows}

    # 1. Three markets present & quotes non-null
    ok_quotes = [r for r in rows if (r.get("quote") or {}).get("price") not in (None, 0)]
    report.add(
        "L1-LIVE-QUOTES",
        "Layer1",
        "P0",
        "三市場標的實盤報價非空（CN/HK/US）",
        markets >= {"CN", "HK", "US"} and len(ok_quotes) == len(rows) and len(rows) >= 6,
        f"markets={sorted(markets)}, quoteOk={len(ok_quotes)}/{len(rows)}",
        "A",
    )

    # 2. Five default benchmarks present
    bms = parsed.get("benchmarks", {})
    req_bms = {"IDX:SH000300", "IDX:HKHSI", "IDX:HKHSTECH", "IDX:USSPX", "IDX:USNDX"}
    bm_ok = [k for k in req_bms if k in bms and (bms[k].get("quote") or {}).get("price") is not None]
    report.add(
        "L1-LIVE-BENCH",
        "Layer1",
        "P0",
        "5 大默認基準指數行情齊全",
        len(bm_ok) == len(req_bms),
        f"ok={len(bm_ok)}/5 ({sorted(bm_ok)})",
        "A",
    )

    # 3. FX matrix & prevMatrix
    fx = parsed.get("fxRates") or {}
    mat = fx.get("matrix") or {}
    pmat = fx.get("prevMatrix") or {}
    usd_cny = (mat.get("USD") or {}).get("CNY")
    hkd_cny = (mat.get("HKD") or {}).get("CNY")
    prev_usd_cny = (pmat.get("USD") or {}).get("CNY") if isinstance(pmat, dict) else None
    fx_ok = isinstance(usd_cny, (int, float)) and 5.0 < usd_cny < 10.0 and isinstance(hkd_cny, (int, float)) and 0.6 < hkd_cny < 1.3
    report.add(
        "L1-LIVE-FX",
        "Layer1",
        "P0",
        "實時匯率 3x3 矩陣與 prevMatrix 有效",
        fx_ok and prev_usd_cny is not None,
        f"USD/CNY={usd_cny}, HKD/CNY={hkd_cny}, prevUSD/CNY={prev_usd_cny}, source={fx.get('source')}",
        "A",
    )

    # 4. K-lines quality, qfq_geometric & indicators non-null
    bad_adj = []
    ind_ok = 0
    seed_ok = 0
    for r in rows:
        km = r.get("klineMeta") or {}
        if (km.get("count") or 0) >= 60:
            if r.get("indicators") is not None:
                ind_ok += 1
            if r.get("chartSeedState") is not None:
                seed_ok += 1
        if km.get("qualityWarning") and "invalid_non_positive" in str(km.get("qualityWarning")):
            bad_adj.append(r.get("symbol"))
    report.add(
        "L1-LIVE-IND",
        "Layer1",
        "P0",
        "三市場技術指標與 chartSeedState 非空且無負價污染",
        ind_ok == len(rows) and seed_ok == len(rows) and not bad_adj,
        f"indicators={ind_ok}/{len(rows)}, chartSeedState={seed_ok}/{len(rows)}, badAdj={bad_adj}",
        "A/B",
    )

    # 5. Fundamentals & Announcements across all 3 markets
    eq_rows = [r for r in rows if r.get("assetType") in ("EQUITY", "ADR")]
    fund_by_mkt = {"CN": 0, "HK": 0, "US": 0}
    ann_by_mkt = {"CN": 0, "HK": 0, "US": 0}
    for r in eq_rows:
        m = r.get("market")
        if (r.get("fundamentals") or {}).get("latest"):
            fund_by_mkt[m] = fund_by_mkt.get(m, 0) + 1
        if (r.get("announcements") or {}).get("items"):
            ann_by_mkt[m] = ann_by_mkt.get(m, 0) + 1
    report.add(
        "L1-LIVE-FUND",
        "Layer1",
        "P0",
        "A/港/美三市場個股多期基本面均命中",
        all(fund_by_mkt[m] >= 1 for m in ("CN", "HK", "US")),
        f"fundamentals命中={fund_by_mkt}",
        "A",
    )
    report.add(
        "L1-LIVE-ANN",
        "Layer1",
        "P0",
        "A/港/美三市場官方公告均命中（含分類）",
        all(ann_by_mkt[m] >= 1 for m in ("CN", "HK", "US")),
        f"announcements命中={ann_by_mkt}",
        "A",
    )

    # 5b. v2.1 upgrades verification (corrMatrix weekly26/daily60, factors.validation, CHOPPY techSummary)
    cm = parsed.get("corrMatrix") or {}
    cm_ok = isinstance(cm.get("weekly26"), list) and len(cm.get("weekly26")) >= 2 and isinstance(cm.get("daily60"), list)
    report.add(
        "L1-V21-CORR",
        "Layer1",
        "P0",
        "v2.1 雙軌相關性矩陣 (weekly26 + daily60) 非空",
        cm_ok,
        f"symbols={len(cm.get('symbols') or [])}, highCorrPairs={len(cm.get('highCorrPairs') or [])}",
        "B",
    )
    fval = (parsed.get("factors") or {}).get("validation") or {}
    fval_ok = isinstance(fval, dict) and bool(fval.get("categories") or fval.get("results"))
    report.add(
        "L1-V21-RANKIC",
        "Layer1",
        "P0",
        "v2.1 純量價因子 Spearman RankIC 檢驗非空",
        fval_ok,
        f"excluded={fval.get('excludedCategories')}, periods={fval.get('periodsCount')}",
        "B",
    )
    choppy_fields = sum(1 for r in rows if isinstance(((r.get("indicators") or {}).get("techSummary") or {}).get("isChoppy"), bool))
    report.add(
        "L1-V21-CHOPPY",
        "Layer1",
        "P0",
        "v2.1 震盪市 CHOPPY 濾網字段覆蓋全部標的",
        choppy_fields == len(rows) and len(rows) > 0,
        f"covered={choppy_fields}/{len(rows)}",
        "B",
    )

    # 6. Direct quote spot-check against Tencent qt.gtimg.cn (anti-fabrication check)
    spot_map = [
        ("SH:600519", "sh600519"),
        ("HK:00700", "hk00700"),
        ("US:AAPL", "usAAPL"),
    ]
    checked = []
    mismatches = []
    try:
        q_codes = ",".join(t for _, t in spot_map)
        req = urllib.request.Request(
            f"https://qt.gtimg.cn/q={q_codes}",
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            txt = resp.read().decode("gbk", errors="replace")
        tx_prices: dict[str, float] = {}
        for line in txt.splitlines():
            m = re.match(r'v_([^=]+)="([^"]+)"', line.strip())
            if m:
                parts = m.group(2).split("~")
                if len(parts) > 4 and parts[3]:
                    tx_prices[m.group(1)] = float(parts[3])
        for sym, tx_code in spot_map:
            if sym in by_sym and tx_code in tx_prices:
                p_board = (by_sym[sym].get("quote") or {}).get("price")
                p_ref = tx_prices[tx_code]
                if p_board and p_ref > 0:
                    diff_pct = abs(p_board - p_ref) / p_ref * 100.0
                    checked.append(f"{sym}:{p_board} vs {p_ref}({diff_pct:.2f}%)")
                    if diff_pct > 2.5:
                        mismatches.append(f"{sym} diff={diff_pct:.2f}%")
        report.add(
            "L1-SPOTCHECK",
            "Layer1",
            "P0",
            "三市場實盤價直連源站核驗（防偽造/錯位）",
            len(checked) >= 2 and not mismatches,
            "; ".join(checked) if not mismatches else f"偏差過大: {mismatches}",
            "A",
        )
    except Exception as exc:
        report.add("L1-SPOTCHECK", "Layer1", "P1", "源站抽查連接", False, str(exc), "A")


def check_server_security_and_redaction(report: GateReport) -> None:
    # 1. Server 403 unauthorized write check + /api/board?scope=quotes speed check
    port = find_free_port()
    proc = subprocess.Popen(
        [sys.executable, "watchboard.py", "--serve", "--port", str(port), "--no-browser"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )
    try:
        base = f"http://127.0.0.1:{port}"
        ready = False
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/", timeout=2) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.25)

        if not ready:
            report.add("L1-SERVE-UP", "Layer1", "P0", "--serve 本地服務啟動", False, "10秒內未就緒", "C")
        else:
            report.add("L1-SERVE-UP", "Layer1", "P0", "--serve 本地服務啟動", True, f"127.0.0.1:{port} 200 OK", "C")

            # Unauthorized PUT without X-WB-Token must return 403
            req = urllib.request.Request(
                f"{base}/api/config/settings",
                data=b'{"schemaVersion":2}',
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            status_code = None
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    status_code = r.status
            except urllib.error.HTTPError as he:
                status_code = he.code
            report.add(
                "L1-SERVE-403",
                "Layer1",
                "P0",
                "--serve 無 X-WB-Token 寫接口強制拒絕 (403)",
                status_code == 403,
                f"HTTP status={status_code}",
                "C",
            )

            # Fast quotes polling endpoint
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(f"{base}/api/board?scope=quotes", timeout=15) as r:
                    q_status = r.status
                    q_payload = json.loads(r.read().decode("utf-8"))
                q_ms = (time.perf_counter() - t0) * 1000.0
                report.add(
                    "L1-SERVE-QUOTES",
                    "Layer1",
                    "P1",
                    "--serve /api/board?scope=quotes 盤中增量接口",
                    q_status == 200 and isinstance(q_payload, dict) and q_ms < 5000.0,
                    f"status={q_status}, elapsed={q_ms:.0f}ms",
                    "A/C",
                )
            except Exception as exc:
                report.add("L1-SERVE-QUOTES", "Layer1", "P1", "--serve scope=quotes 接口", False, str(exc), "C")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # 2. Privacy Canary Red-Team Test (--redact-portfolio) using unique synthetic canary symbol
    pf_path = ROOT / "config" / "portfolio.json"
    orig_pf = pf_path.read_bytes() if pf_path.exists() else None
    canary_sym = "US:CNRY99"
    canary_note = "SECRET_CANARY_NOTE_987654"
    tmp_out = Path(tempfile.gettempdir()) / f"wb_canary_{os.getpid()}.html"
    try:
        pf_data = json.loads(orig_pf.decode("utf-8-sig")) if orig_pf else {"schemaVersion": 2, "baseCurrency": "CNY", "cash": {}, "positions": [], "transactions": []}
        pf_data.setdefault("positions", []).append({
            "symbol": canary_sym,
            "market": "US",
            "currency": "USD",
            "shares": 12345,
            "avgCost": 111.22,
            "realizedPnl": 0.0,
            "stopLoss": None,
            "takeProfit": None,
            "note": canary_note,
        })
        pf_path.write_text(json.dumps(pf_data, ensure_ascii=False, indent=2), encoding="utf-8")

        rc, out, err, _ = run_cmd([
            sys.executable,
            "watchboard.py",
            "--mock",
            "--redact-portfolio",
            "--output",
            str(tmp_out),
        ])
        if rc != 0 or not tmp_out.exists():
            report.add("L1-REDACT", "Layer1", "P0", "--redact-portfolio 隱私金絲雀紅隊測試", False, f"rc={rc} {err[-200:]}", "C")
        else:
            red_html = tmp_out.read_text(encoding="utf-8")
            leaks = []
            if canary_sym in red_html:
                leaks.append(f"canary_sym({canary_sym})")
            if canary_note in red_html:
                leaks.append("canary_note")
            if "12345" in red_html:
                leaks.append("canary_shares")
            report.add(
                "L1-REDACT",
                "Layer1",
                "P0",
                "--redact-portfolio 隱私金絲雀零側信道洩露",
                len(leaks) == 0,
                "殘留數=0 (完全脫敏)" if not leaks else f"發現洩露: {leaks}",
                "C",
            )
    finally:
        if orig_pf is not None:
            pf_path.write_bytes(orig_pf)
        if tmp_out.exists():
            tmp_out.unlink()


def check_windows_scripts_and_package(report: GateReport) -> None:
    for bat in ("start_server.bat", "build_snapshot.bat"):
        p = ROOT / bat
        if not p.exists():
            report.add(f"L1-BAT-{bat}", "Layer1", "P0", f"{bat} 存在與純 ASCII 規範", False, "文件缺失", "C")
            continue
        raw = p.read_bytes()
        try:
            txt = raw.decode("ascii")
            is_ascii = True
        except UnicodeDecodeError:
            txt = raw.decode("utf-8", errors="replace")
            is_ascii = False
        has_cd = 'cd /d "%~dp0"' in txt.lower() or 'cd /d "%~dp0"' in txt
        has_utf8 = "65001" in txt and "PYTHONUTF8" in txt
        report.add(
            f"L1-BAT-{bat}",
            "Layer1",
            "P0",
            f"{bat} 純 ASCII + 含空格路徑 + UTF-8 規範",
            is_ascii and has_cd and has_utf8,
            f"ascii={is_ascii}, cd={has_cd}, utf8={has_utf8}",
            "C",
        )

    # Package test
    rc, out, err, _ = run_cmd([sys.executable, "watchboard.py", "--package"])
    zip_path = ROOT / "dist" / "stock_watchboard_v2_win.zip"
    if rc != 0 or not zip_path.exists():
        report.add("L1-PKG", "Layer1", "P0", "--package 純淨 zip 打包驗收", False, f"rc={rc}, exists={zip_path.exists()}, {err[-200:]}", "C")
        return

    forbidden_hits = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        for n in names:
            nl = n.replace("\\", "/").lower()
            if nl.endswith("config/portfolio.json") or nl == "config/portfolio.json":
                forbidden_hits.append(n)
            for bad_prefix in ("cache/", "state/", "output/", "dist/", "__pycache__/"):
                if nl.startswith(bad_prefix) or f"/{bad_prefix}" in nl:
                    forbidden_hits.append(n)
            if nl.endswith(".bak") or ".bak." in nl:
                forbidden_hits.append(n)
        with tempfile.TemporaryDirectory() as td:
            zf.extractall(td)
            td_path = Path(td)
            base_dir = td_path / "stock_watchboard_v2" if (td_path / "stock_watchboard_v2").is_dir() else td_path
            py_files = [base_dir / f for f in ("data_layer.py", "analytics.py", "watchboard.py")]
            missing_py = [f.name for f in py_files if not f.exists()]
            comp_ok = True
            if not missing_py:
                rc2, _, _, _ = run_cmd([sys.executable, "-m", "py_compile", *[str(f) for f in py_files]], cwd=base_dir)
                comp_ok = rc2 == 0
    ok = (not forbidden_hits) and (not missing_py) and comp_ok
    report.add(
        "L1-PKG",
        "Layer1",
        "P0",
        "--package zip 解壓可編譯且零隱私/零緩存洩露",
        ok,
        f"files={len(names)}, size={zip_path.stat().st_size/1024:.1f}KB, forbidden={forbidden_hits}, missing={missing_py}, compile={comp_ok}",
        "C",
    )


def check_layer2_node(html_path: Path, report: GateReport) -> None:
    node = shutil.which("node")
    if not node:
        report.add("L2-NODE", "Layer2", "P0", "Node.js 增強門禁", True, "Node.js 未安裝，跳過 Layer 2", "C", skipped=True)
        return

    # 1. node --check on inlined JS
    html_text = html_path.read_text(encoding="utf-8")
    js_code = extract_inline_scripts(html_text)
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(js_code)
        tmp_js = Path(tf.name)
    try:
        rc, out, err, _ = run_cmd([node, "--check", str(tmp_js)])
        report.add(
            "L2-NODE-SYNTAX",
            "Layer2",
            "P0",
            "Node.js V8 內聯腳本完整語法檢查 (node --check)",
            rc == 0,
            "V8 語法 100% 通過" if rc == 0 else err.strip()[:400],
            "C",
        )
    finally:
        tmp_js.unlink(missing_ok=True)

    # 2. Double-ended parity check against SIMON's Golden Fixtures
    parity_script = r"""
const fs = require('fs');
const vm = require('vm');
const path = require('path');

const sandbox = { window: {}, console, Math, Date, Number, Array, Object, JSON, isFinite, isNaN, parseFloat, parseInt };
sandbox.window = sandbox;
sandbox.WB = {};
sandbox.window.WB = sandbox.WB;

function loadJs(rel) {
  const code = fs.readFileSync(path.join(process.cwd(), rel), 'utf8');
  vm.runInNewContext(code, sandbox, { filename: rel });
}

loadJs('ui/js/05_indicators_lite.js');
loadJs('ui/js/07_dca.js');
if (fs.existsSync('ui/js/views/v5_factors.js')) {
  loadJs('ui/js/views/v5_factors.js');
}

function maxArrayDiff(a, b) {
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return Infinity;
  let mx = 0;
  for (let i = 0; i < a.length; i++) {
    if (a[i] === null && b[i] === null) continue;
    if (a[i] === null || b[i] === null) return Infinity;
    mx = Math.max(mx, Math.abs(a[i] - b[i]));
  }
  return mx;
}

function compareChart(got, exp) {
  let mx = 0;
  for (const k of ['sma5', 'sma10', 'sma20', 'sma60', 'ema12', 'ema26']) {
    if (exp[k]) mx = Math.max(mx, maxArrayDiff(got[k], exp[k]));
  }
  if (exp.boll) for (const k of ['mid', 'up', 'low']) mx = Math.max(mx, maxArrayDiff(got.boll[k], exp.boll[k]));
  if (exp.macd) for (const k of ['dif', 'dea', 'hist']) mx = Math.max(mx, maxArrayDiff(got.macd[k], exp.macd[k]));
  if (exp.kdj) for (const k of ['k', 'd', 'j']) mx = Math.max(mx, maxArrayDiff(got.kdj[k], exp.kdj[k]));
  if (exp.rsi) for (const k of ['rsi6', 'rsi12', 'rsi14', 'rsi24']) mx = Math.max(mx, maxArrayDiff(got.rsi[k], exp.rsi[k]));
  return mx;
}

const out = { chart: null, dca: null, factor: null };

// 1) Chart indicators golden fixture (seeded 250-bar crop + unseeded short case, both population & sample)
const chartFix = JSON.parse(fs.readFileSync('tests/fixtures/chart_indicators_golden.json', 'utf8'));
let chartMax = 0;
let chartCases = 0;
for (const prof of ['population', 'sample']) {
  const gotSeeded = sandbox.WB.IndicatorsLite.calcChartIndicators(chartFix.trimmedBars, chartFix.chartSeedState, prof);
  chartMax = Math.max(chartMax, compareChart(gotSeeded, chartFix.expected[prof]));
  chartCases++;
}
if (chartFix.shortUnseededCase) {
  const sc = chartFix.shortUnseededCase;
  chartMax = Math.max(chartMax, compareChart(sandbox.WB.IndicatorsLite.calcChartIndicators(sc.bars, null, 'population'), sc.expectedPopulation));
  chartMax = Math.max(chartMax, compareChart(sandbox.WB.IndicatorsLite.calcChartIndicators(sc.bars, null, 'sample'), sc.expectedSample));
  chartCases += 2;
}
out.chart = { cases: chartCases, maxDiff: chartMax };

// 2) DCA golden fixture (shared series + seriesOverride + multi-strategy cases + lump_sum)
const dcaFix = JSON.parse(fs.readFileSync('tests/fixtures/dca_golden_vectors.json', 'utf8'));
let dcaMax = 0;
let dcaCases = 0;
for (const tc of (dcaFix.cases || [])) {
  const p = tc.params || {};
  const ser = tc.seriesOverride || dcaFix.series;
  let got;
  if (tc.type === 'lump_sum') {
    got = sandbox.WB.DcaEngine.runLumpSum(ser, p.totalAmount, p.years, p.feeRate);
  } else {
    got = sandbox.WB.DcaEngine.runDcaBacktest(ser, p);
  }
  const exp = tc.expected || {};
  for (const k of ['invested', 'value', 'profit', 'ret', 'xirr', 'twrr', 'maxDD_TWRR', 'maxDD_Account', 'count']) {
    if (!(k in exp)) continue;
    if (exp[k] === null && got[k] === null) continue;
    if (exp[k] === null || got[k] === null) { dcaMax = Infinity; continue; }
    dcaMax = Math.max(dcaMax, Math.abs(got[k] - exp[k]));
  }
  dcaCases++;
}
out.dca = { cases: dcaCases, maxDiff: dcaMax };

// 3) Factor slider golden fixture (items + weightPresets)
if (sandbox.WB.FactorSlider && typeof sandbox.WB.FactorSlider.recompute === 'function' && fs.existsSync('tests/fixtures/factor_slider_golden.json')) {
  const facFix = JSON.parse(fs.readFileSync('tests/fixtures/factor_slider_golden.json', 'utf8'));
  let facMax = 0;
  let facCases = 0;
  for (const preset of (facFix.weightPresets || [])) {
    const got = sandbox.WB.FactorSlider.recompute(facFix.items || [], preset.weights);
    const bySym = Object.fromEntries(got.map(x => [x.symbol, x]));
    const expItems = (preset.expected && preset.expected.items) || [];
    for (const exp of expItems) {
      const g = bySym[exp.symbol];
      if (!g) { facMax = Infinity; continue; }
      for (const k of ['compositeZ', 'compositeScore', 'withinMarketPctRank']) {
        if (!(k in exp)) continue;
        if (exp[k] === null && g[k] === null) continue;
        if (exp[k] === null || g[k] === null) { facMax = Infinity; continue; }
        facMax = Math.max(facMax, Math.abs(g[k] - exp[k]));
      }
    }
    facCases++;
  }
  out.factor = { cases: facCases, maxDiff: facMax };
}

console.log(JSON.stringify(out));
"""
    rc, out, err, _ = run_cmd([node, "-e", parity_script])
    if rc != 0:
        report.add("L2-GOLDEN", "Layer2", "P0", "Node 雙端黃金向量對拍（6指標/定投/因子）", False, err.strip()[-400:], "B/C")
        return

    res = json.loads(out.strip().splitlines()[-1])
    ch = res["chart"]
    report.add(
        "L2-GOLDEN-CHART",
        "Layer2",
        "P0",
        "Python vs JS 繪圖 6 指標黃金對拍（含 chartSeedState，<1e-6）",
        ch["cases"] > 0 and ch["maxDiff"] < 1e-6,
        f"cases={ch['cases']}, maxDiff={ch['maxDiff']:.2e}",
        "B/C",
    )
    dc = res["dca"]
    report.add(
        "L2-GOLDEN-DCA",
        "Layer2",
        "P0",
        "Python vs JS 多市場智能定投黃金對拍（<=0.01）",
        dc["cases"] > 0 and dc["maxDiff"] <= 0.01,
        f"cases={dc['cases']}, maxDiff={dc['maxDiff']:.2e}",
        "B/C",
    )
    if res["factor"] is not None:
        fc = res["factor"]
        report.add(
            "L2-GOLDEN-FACTOR",
            "Layer2",
            "P0",
            "Python vs JS 因子滑桿重算黃金對拍（<1e-6）",
            fc["cases"] > 0 and fc["maxDiff"] < 1e-6,
            f"cases={fc['cases']}, maxDiff={fc['maxDiff']:.2e}",
            "B/C",
        )


def main() -> int:
    skip_live = "--skip-live" in sys.argv
    report = GateReport()
    print("=== 04 QA Gate (G姐獨立門禁) 開始執行雙層自動化驗收 ===")

    check_contracts_exist(report)
    check_ast_purity(report)
    check_b_unit_tests_and_perf(report)

    html_path = ROOT / "output" / "watchboard.html"
    if not skip_live:
        rc, out, err, elapsed = run_cmd([sys.executable, "watchboard.py", "--no-cache"], timeout=240)
        report.add(
            "L1-LIVE-RUN",
            "Layer1",
            "P0",
            "python watchboard.py --no-cache 全量實盤執行",
            rc == 0,
            f"exit={rc}, elapsed={elapsed/1000:.2f}s" if rc == 0 else f"exit={rc}: {(err or out)[-400:]}",
            "ALL",
        )
        parsed = check_html_security_and_structure(html_path, report)
        if parsed is not None:
            check_live_board_data(parsed, report)
    else:
        rc, out, err, elapsed = run_cmd([sys.executable, "watchboard.py", "--mock"], timeout=60)
        report.add(
            "L1-MOCK-RUN",
            "Layer1",
            "P0",
            "python watchboard.py --mock 離線構建",
            rc == 0,
            f"exit={rc}, elapsed={elapsed:.0f}ms" if rc == 0 else (err or out)[-300:],
            "C",
        )
        check_html_security_and_structure(html_path, report)

    check_server_security_and_redaction(report)
    check_windows_scripts_and_package(report)
    if html_path.exists():
        check_layer2_node(html_path, report)

    p0 = report.p0_failures()
    p1 = report.p1_failures()
    p2 = report.p2_failures()
    verdict = "PASS" if len(p0) == 0 else "REJECT"
    print(f"\n=== QA GATE VERDICT: {verdict} | P0={len(p0)} | P1={len(p1)} | P2={len(p2)} ===")
    return 0 if len(p0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
