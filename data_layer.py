"""
Stock Watchboard v2 — Data Layer (Agent A / OLIVA)
100% Python 3.11+ standard library, zero third-party dependencies, zero paid API keys.

Public API (locked by contracts/contracts_v2.md):
  - fetch_all(symbols_spec, settings, allow_cache=True, include_fx_history=True) -> dict
  - fetch_quotes_only(symbols_spec, settings, allow_cache=False) -> dict
  - fetch_kline_single(symbol, settings, years=10, allow_cache=True, anchor_quote=None) -> dict
  - fetch_fx_history(settings, start_date=None, end_date=None, allow_cache=True) -> dict
  - resolve_symbol(raw_input, settings, allow_network=True) -> dict
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import gzip
import html
import json
import math
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# ==============================================================================
# Constants & Paths
# ==============================================================================

SCHEMA_VERSION = "2.0"
BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
KLINE_CACHE_DIR = CACHE_DIR / "klines"
FUND_CACHE_DIR = CACHE_DIR / "fundamentals"
SEC_FACTS_CACHE_DIR = CACHE_DIR / "sec_facts"
ANN_CACHE_DIR = CACHE_DIR / "announcements"
REGISTRY_PATH = CACHE_DIR / "symbol_registry.json"
SEC_TICKERS_PATH = CACHE_DIR / "sec_tickers.json"
HKEX_ACTIVESTOCK_PATH = CACHE_DIR / "hkex_activestock.json"
CIRCUIT_STATE_PATH = CACHE_DIR / "circuit_state.json"
FX_HISTORY_PATH = CACHE_DIR / "fx_history.json"
QUOTES_SNAPSHOT_PATH = CACHE_DIR / "quotes_snapshot.json"

SSL_CTX = ssl.create_default_context()

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

WINDOWS_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
})

DEFAULT_BENCHMARKS: list[str] = [
    "IDX:SH000300",
    "IDX:HKHSI",
    "IDX:HKHSTECH",
    "IDX:USSPX",
    "IDX:USNDX",
]

BENCHMARK_CATALOG: dict[str, dict[str, Any]] = {
    "IDX:SH000300": {
        "symbol": "IDX:SH000300",
        "name": "沪深300",
        "market": "CN",
        "exchange": "INDEX",
        "code": "SH000300",
        "currency": "CNY",
        "eastmoneySecid": "1.000300",
        "tencentCode": "sh000300",
        "yahooSymbol": None,
    },
    "IDX:HKHSI": {
        "symbol": "IDX:HKHSI",
        "name": "恒生指数",
        "market": "HK",
        "exchange": "INDEX",
        "code": "HKHSI",
        "currency": "HKD",
        "eastmoneySecid": "100.HSI",
        "tencentCode": "hkHSI",
        "yahooSymbol": "^HSI",
    },
    "IDX:HKHSTECH": {
        "symbol": "IDX:HKHSTECH",
        "name": "恒生科技指数",
        "market": "HK",
        "exchange": "INDEX",
        "code": "HKHSTECH",
        "currency": "HKD",
        "eastmoneySecid": "124.HSTECH",
        "tencentCode": "hkHSTECH",
        "yahooSymbol": None,
    },
    "IDX:USSPX": {
        "symbol": "IDX:USSPX",
        "name": "标普500",
        "market": "US",
        "exchange": "INDEX",
        "code": "USSPX",
        "currency": "USD",
        "eastmoneySecid": "100.SPX",
        "tencentCode": "us.INX",
        "yahooSymbol": "^GSPC",
    },
    "IDX:USNDX": {
        "symbol": "IDX:USNDX",
        "name": "纳斯达克100",
        "market": "US",
        "exchange": "INDEX",
        "code": "USNDX",
        "currency": "USD",
        "eastmoneySecid": "100.NDX100",
        "tencentCode": "us.NDX",
        "yahooSymbol": "^NDX",
    },
    "IDX:SZ399006": {
        "symbol": "IDX:SZ399006",
        "name": "创业板指",
        "market": "CN",
        "exchange": "INDEX",
        "code": "SZ399006",
        "currency": "CNY",
        "eastmoneySecid": "0.399006",
        "tencentCode": "sz399006",
        "yahooSymbol": "399006.SZ",
    },
    "IDX:SH000001": {
        "symbol": "IDX:SH000001",
        "name": "上证指数",
        "market": "CN",
        "exchange": "INDEX",
        "code": "SH000001",
        "currency": "CNY",
        "eastmoneySecid": "1.000001",
        "tencentCode": "sh000001",
        "yahooSymbol": "000001.SS",
    },
    "IDX:SZ399001": {
        "symbol": "IDX:SZ399001",
        "name": "深证成指",
        "market": "CN",
        "exchange": "INDEX",
        "code": "SZ399001",
        "currency": "CNY",
        "eastmoneySecid": "0.399001",
        "tencentCode": "sz399001",
        "yahooSymbol": "399001.SZ",
    },
    "IDX:SH000688": {
        "symbol": "IDX:SH000688",
        "name": "科创50",
        "market": "CN",
        "exchange": "INDEX",
        "code": "SH000688",
        "currency": "CNY",
        "eastmoneySecid": "1.000688",
        "tencentCode": "sh000688",
        "yahooSymbol": None,
    },
    "IDX:USDJI": {
        "symbol": "IDX:USDJI",
        "name": "道琼斯工业",
        "market": "US",
        "exchange": "INDEX",
        "code": "USDJI",
        "currency": "USD",
        "eastmoneySecid": "100.DJIA",
        "tencentCode": "us.DJI",
        "yahooSymbol": "^DJI",
    },
}

INDEX_ALIASES: dict[str, str] = {
    "SH000300": "IDX:SH000300",
    "000300.SH": "IDX:SH000300",
    "CSI300": "IDX:SH000300",
    "HKHSI": "IDX:HKHSI",
    "HSI": "IDX:HKHSI",
    "^HSI": "IDX:HKHSI",
    "HKHSTECH": "IDX:HKHSTECH",
    "HSTECH": "IDX:HKHSTECH",
    "USSPX": "IDX:USSPX",
    "US_SPX": "IDX:USSPX",
    "SPX": "IDX:USSPX",
    "^GSPC": "IDX:USSPX",
    "US.INX": "IDX:USSPX",
    "USNDX": "IDX:USNDX",
    "US_NDX": "IDX:USNDX",
    "NDX": "IDX:USNDX",
    "NDX100": "IDX:USNDX",
    "^NDX": "IDX:USNDX",
    "US.NDX": "IDX:USNDX",
    "SZ399006": "IDX:SZ399006",
    "SH000001": "IDX:SH000001",
    "SZ399001": "IDX:SZ399001",
    "SH000688": "IDX:SH000688",
    "USDJI": "IDX:USDJI",
    "DJIA": "IDX:USDJI",
    "^DJI": "IDX:USDJI",
}

KNOWN_US_ETFS: dict[str, str] = {
    "SPY": "S&P 500",
    "VOO": "S&P 500",
    "IVV": "S&P 500",
    "QQQ": "Nasdaq 100",
    "QQQM": "Nasdaq 100",
    "VTI": "CRSP US Total Market",
    "DIA": "Dow Jones Industrial Average",
    "IWM": "Russell 2000",
    "TLT": "ICE U.S. Treasury 20+ Year Bond",
    "GLD": "LBMA Gold Price",
    "SLV": "LBMA Silver Price",
    "ARKK": "ARK Innovation",
    "SMH": "MVIS US Listed Semiconductor 25",
    "SOXX": "ICE Semiconductor",
    "XLF": "Financial Select Sector",
    "XLK": "Technology Select Sector",
    "XLE": "Energy Select Sector",
    "XLV": "Health Care Select Sector",
    "KWEB": "CSI Overseas China Internet",
    "FXI": "FTSE China 50",
    "ASHR": "CSI 300",
    "EEM": "MSCI Emerging Markets",
    "VWO": "FTSE Emerging Markets",
    "VEA": "FTSE Developed Markets",
    "SCHD": "Dow Jones U.S. Dividend 100",
    "JEPI": "S&P 500 Covered Call",
    "VNQ": "MSCI US Investable Market Real Estate",
    "AGG": "Bloomberg US Aggregate Bond",
    "BND": "Bloomberg US Aggregate Float Adjusted",
    "HYG": "Markit iBoxx USD Liquid High Yield",
    "TQQQ": "Nasdaq 100 (3x)",
    "SQQQ": "Nasdaq 100 (-3x)",
    "SOXL": "ICE Semiconductor (3x)",
    "UPRO": "S&P 500 (3x)",
}

KNOWN_HK_ETFS: dict[str, str] = {
    "02800": "恒生指数",
    "02822": "富时中国A50",
    "02823": "富时中国A50",
    "02828": "恒生中国企业指数",
    "03033": "恒生科技指数",
    "03067": "恒生科技指数",
    "03188": "沪深300",
    "02801": "MSCI中国",
    "03010": "MSCI亚洲除日本",
    "03110": "恒生高股息率指数",
    "02840": "黄金现货",
    "03037": "恒生科技指数",
}

KNOWN_CN_ETF_TRACKING: dict[str, str] = {
    "510300": "沪深300",
    "510310": "沪深300",
    "510330": "沪深300",
    "159919": "沪深300",
    "510050": "上证50",
    "510500": "中证500",
    "512100": "中证1000",
    "588000": "科创50",
    "159915": "创业板指",
    "513050": "中证海外中国互联网50",
    "513100": "纳斯达克100",
    "513500": "标普500",
    "513180": "恒生科技指数",
    "513330": "恒生互联网科技业",
    "518880": "黄金现货(AU9999)",
    "510880": "上证红利",
    "512890": "中证红利低波动",
}

KNOWN_US_ADRS: frozenset[str] = frozenset({
    "BABA", "JD", "PDD", "BIDU", "NTES", "NIO", "XPEV", "LI", "TME", "BILI",
    "FUTU", "TSM", "ASML", "NVO", "SONY", "TM", "SAP", "UL", "BP", "SHEL",
    "HSBC", "RY", "TD", "SE", "GRAB", "MELI", "NU", "VALE", "PBR", "INFY",
    "HDB", "IBN", "YUMC", "ZTO", "BEKE", "TCOM", "VIPS", "MNSO", "QFIN",
    "ARM", "AZN", "GSK", "SNY", "DEO", "RIO", "BHP", "TTE", "EQNR", "ERIC",
    "NOK", "ING", "SAN", "BBVA", "SMFG", "MUFG", "MFG", "KB", "SHG",
})

KNOWN_HK_REITS: frozenset[str] = frozenset({
    "00823", "00405", "00778", "02778", "00435", "00808", "01426", "01275", "02191", "00625",
})

# SEC 8-K Item Chinese translations (zero-LLM deterministic mapping)
SEC_8K_ITEMS_ZH: dict[str, str] = {
    "1.01": "签署重大协议",
    "1.02": "终止重大协议",
    "1.03": "破产或接管",
    "1.05": "重大网络安全事件",
    "2.01": "完成重大资产收购或处置",
    "2.02": "业绩与经营状况公告",
    "2.03": "重大直接财务义务/发债",
    "2.04": "触发财务义务加速到期",
    "2.05": "退出或重组费用",
    "2.06": "重大资产减值",
    "3.01": "上市资格或退市通知",
    "3.02": "未注册股权证券发行",
    "3.03": "证券持有人权利重大变更",
    "4.01": "审计师变更",
    "4.02": "财报重述/不可依赖提示",
    "5.01": "公司控制权变更",
    "5.02": "董事或核心高管人事变动",
    "5.03": "公司章程或财年修订",
    "5.07": "股东大会投票结果",
    "5.08": "股东董事提名",
    "7.01": "FD规则重大信息披露",
    "8.01": "其他重要事项",
    "9.01": "财务报表与附件",
}

SEC_FORM_TITLES_ZH: dict[str, str] = {
    "10-K": "年度财务报告 (10-K)",
    "10-K/A": "年度财务报告修订 (10-K/A)",
    "10-Q": "季度财务报告 (10-Q)",
    "10-Q/A": "季度财务报告修订 (10-Q/A)",
    "20-F": "外国发行人年度报告 (20-F)",
    "20-F/A": "外国发行人年度报告修订 (20-F/A)",
    "40-F": "加拿大发行人年度报告 (40-F)",
    "6-K": "外国发行人临时报告 (6-K)",
    "6-K/A": "外国发行人临时报告修订 (6-K/A)",
    "8-K": "重大事项临时公告 (8-K)",
    "8-K/A": "重大事项公告修订 (8-K/A)",
    "DEF 14A": "股东大会委托投票说明书 (DEF 14A)",
}

# Core XBRL tags (~25 concepts + synonyms) for SEC companyfacts trimming (<50KB)
SEC_CORE_XBRL_MAP: dict[str, list[str]] = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "InterestAndDividendIncomeOperating",
        "Revenue",
    ],
    "grossProfit": ["GrossProfit"],
    "operatingProfit": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "netProfit": [
        "NetIncomeLoss",
        "ProfitLoss",
        "ProfitLossAttributableToOwnersOfParent",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ],
    "epsBasic": ["EarningsPerShareBasic", "BasicEarningsLossPerShare"],
    "epsDiluted": ["EarningsPerShareDiluted", "DilutedEarningsLossPerShare"],
    "totalAssets": ["Assets"],
    "totalLiabilities": ["Liabilities"],
    "totalEquity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "Equity",
    ],
    "parentEquity": [
        "StockholdersEquity",
        "EquityAttributableToOwnersOfParent",
    ],
    "currentAssets": ["AssetsCurrent", "CurrentAssets"],
    "currentLiabilities": ["LiabilitiesCurrent", "CurrentLiabilities"],
    "cashAndEquivalents": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
        "CashAndCashEquivalents",
    ],
    "shortTermDebt": [
        "ShortTermBorrowings",
        "DebtCurrent",
        "LongTermDebtCurrent",
    ],
    "longTermDebt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
    ],
    "operatingCashFlow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "CashFlowsFromUsedInOperatingActivities",
    ],
    "investingCashFlow": [
        "NetCashProvidedByUsedInInvestingActivities",
        "CashFlowsFromUsedInInvestingActivities",
    ],
    "financingCashFlow": [
        "NetCashProvidedByUsedInFinancingActivities",
        "CashFlowsFromUsedInFinancingActivities",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    ],
    "sharesOutstanding": [
        "CommonStockSharesOutstanding",
        "EntityCommonStockSharesOutstanding",
        "WeightedAverageNumberOfDilutedSharesOutstanding",
    ],
    "dividendsPaid": [
        "PaymentsOfDividendsCommonStock",
        "PaymentsOfDividends",
    ],
}

ALL_SEC_CORE_TAGS: frozenset[str] = frozenset(
    tag for tags in SEC_CORE_XBRL_MAP.values() for tag in tags
)

# ==============================================================================
# Thread-Safe Infrastructure: Rate Limiter, Circuit Breaker, Atomic Cache
# ==============================================================================


class _SecRateLimiter:
    """Global <=5 req/s token-bucket/interval guard for SEC EDGAR."""

    def __init__(self, max_per_sec: float = 4.5) -> None:
        self._lock = threading.Lock()
        self._min_interval = 1.0 / max_per_sec
        self._last_ts = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_ts)
            if wait > 0:
                time.sleep(wait)
            self._last_ts = time.monotonic()


class _DomainCircuitBreaker:
    """Per-domain failure breaker with persistent epoch-second state in cache/circuit_state.json."""

    def __init__(self, state_path: Path = CIRCUIT_STATE_PATH) -> None:
        self._lock = threading.Lock()
        self._path = state_path
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, float] = {}
        self._load_locked()

    def _prune_expired_locked(self, now: float) -> bool:
        expired = [dom for dom, until in self._open_until.items() if until <= now]
        for dom in expired:
            self._open_until.pop(dom, None)
            self._failures[dom] = 0
        return bool(expired)

    def _persist_locked(self, now: float | None = None) -> None:
        ts = time.time() if now is None else now
        self._prune_expired_locked(ts)
        payload = {
            "schemaVersion": SCHEMA_VERSION,
            "updatedTs": round(ts, 3),
            "domains": {dom: round(until, 3) for dom, until in sorted(self._open_until.items())},
        }
        try:
            _atomic_write_json(self._path, payload, compact=False)
        except OSError:
            pass

    def _load_locked(self) -> None:
        raw = _read_json_file(self._path)
        if not isinstance(raw, dict):
            return
        now = time.time()
        src = raw.get("domains") if isinstance(raw.get("domains"), dict) else raw
        loaded: dict[str, float] = {}
        had_expired = False
        for dom, val in src.items():
            if not isinstance(dom, str) or dom in ("schemaVersion", "updatedTs"):
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
                until = float(val)
                if until > now:
                    loaded[dom.lower()] = until
                else:
                    had_expired = True
            else:
                had_expired = True
        self._open_until = loaded
        if had_expired:
            self._persist_locked(now)

    def reload(self) -> None:
        with self._lock:
            self._load_locked()

    def ensure_state_file(self) -> None:
        with self._lock:
            now = time.time()
            changed = self._prune_expired_locked(now)
            if changed or not self._path.exists():
                self._persist_locked(now)

    def snapshot(self) -> dict[str, float]:
        with self._lock:
            now = time.time()
            if self._prune_expired_locked(now):
                self._persist_locked(now)
            return dict(self._open_until)

    def is_open(self, domain: str) -> bool:
        dom = domain.lower()
        with self._lock:
            until = self._open_until.get(dom, 0.0)
            if until <= 0.0:
                return False
            now = time.time()
            if now >= until:
                self._open_until.pop(dom, None)
                self._failures[dom] = 0
                self._persist_locked(now)
                return False
            return True

    def record_success(self, domain: str) -> None:
        dom = domain.lower()
        with self._lock:
            self._failures[dom] = 0
            if dom in self._open_until:
                self._open_until.pop(dom, None)
                self._persist_locked()

    def record_failure(self, domain: str, threshold: int = 2, cooldown_sec: float = 120.0) -> None:
        dom = domain.lower()
        with self._lock:
            cnt = self._failures.get(dom, 0) + 1
            self._failures[dom] = cnt
            if cnt >= threshold:
                now = time.time()
                self._open_until[dom] = now + cooldown_sec
                self._persist_locked(now)

    def trip_immediately(self, domain: str, cooldown_sec: float = 180.0) -> None:
        dom = domain.lower()
        with self._lock:
            now = time.time()
            self._open_until[dom] = now + cooldown_sec
            self._persist_locked(now)


_SEC_LIMITER = _SecRateLimiter(max_per_sec=4.5)
_REGISTRY_LOCK = threading.Lock()
_REGISTRY_MEM: dict[str, Any] | None = None
_SEC_TICKERS_LOCK = threading.Lock()
_SEC_TICKERS_MEM: dict[str, str] | None = None
_HKEX_STOCK_MAP_LOCK = threading.Lock()
_HKEX_STOCK_MAP_MEM: dict[str, int] | None = None


def _ensure_cache_dirs() -> None:
    for d in (CACHE_DIR, KLINE_CACHE_DIR, FUND_CACHE_DIR, SEC_FACTS_CACHE_DIR, ANN_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    _BREAKER.ensure_state_file()


def _safe_cache_stem(symbol: str) -> str:
    """Convert canonical symbol into Windows-safe filename stem immune to reserved words."""
    stem = symbol.replace(":", "__")
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem)
    base_upper = stem.split(".")[0].upper()
    if base_upper in WINDOWS_RESERVED_NAMES or not stem:
        stem = f"SYM__{stem}"
    return stem


def _atomic_write_json(path: Path, payload: Any, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    text = (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if compact
        else json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    )
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp_path, path)


def _read_json_file(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


_BREAKER = _DomainCircuitBreaker(CIRCUIT_STATE_PATH)


def _is_fresh(path: Path, ttl_sec: float) -> bool:
    if not path.exists():
        return False
    try:
        return (time.time() - path.stat().st_mtime) < ttl_sec
    except OSError:
        return False


def _clean_num(val: Any) -> float | None:
    """Strict numeric cleaner: rejects None, '-', '', bool, NaN, Inf."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s or s in ("-", "--", "N/A", "null", "None", "NaN", "nan", "inf", "-inf"):
        return None
    try:
        f = float(s.replace(",", ""))
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _clean_int(val: Any) -> int | None:
    f = _clean_num(val)
    if f is None:
        return None
    try:
        return int(round(f))
    except (OverflowError, ValueError):
        return None


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("-", "--", "None", "null"):
        return None
    return s


def _round_opt(val: float | None, digits: int = 4) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def _get_data_cfg(settings: dict[str, Any] | None) -> dict[str, Any]:
    s = settings if isinstance(settings, dict) else {}
    d = s.get("data") if isinstance(s.get("data"), dict) else {}
    return {
        "secUserAgentEmail": str(d.get("secUserAgentEmail") or "").strip(),
        "secSkipPlaceholder": bool(d.get("secSkipPlaceholder", False)),
        "klineYears": max(1, int(d.get("klineYears") or 5)),
        "dcaKlineYears": max(1, int(d.get("dcaKlineYears") or 10)),
        "timeoutSec": max(3.0, float(d.get("timeoutSec") or 10.0)),
        "maxWorkers": max(1, min(16, int(d.get("maxWorkers") or 6))),
    }


def _is_sec_placeholder(value: str) -> bool:
    s = (value or "").strip().lower()
    if not s:
        return True
    for marker in (
        "example.com",
        "example.org",
        "example.net",
        "local.invalid",
        ".invalid",
        "stockwatchboard.local",
        "your_email",
        "you@domain",
        "changeme",
        "placeholder",
    ):
        if marker in s:
            return True
    return False


def _resolve_sec_ua_policy(settings: dict[str, Any] | None) -> tuple[str | None, bool, bool]:
    """
    Resolve SEC EDGAR User-Agent policy.
    Priority: os.environ["SEC_USER_AGENT"] -> settings["data"]["secUserAgentEmail"].
    Returns (user_agent_or_none, config_required, is_defaulted).
    """
    cfg = _get_data_cfg(settings)
    env_ua = (os.environ.get("SEC_USER_AGENT") or "").strip()
    cfg_email = cfg["secUserAgentEmail"]
    skip_placeholder = cfg["secSkipPlaceholder"]

    raw_identity = env_ua if env_ua else cfg_email
    if skip_placeholder and _is_sec_placeholder(raw_identity):
        return None, True, True

    if raw_identity:
        if any(ch in raw_identity for ch in (" ", "(", "/", ";")):
            return raw_identity, False, False
        return f"StockWatchboard/2.1 (hkfubase.com; contact={raw_identity})", False, False

    return "StockWatchboard/2.1 (hkfubase.com; contact=research@stockwatchboard.local)", False, True


def _sec_config_required(settings: dict[str, Any] | None) -> bool:
    _, cfg_req, _ = _resolve_sec_ua_policy(settings)
    return cfg_req


def _sec_headers(settings: dict[str, Any] | None) -> dict[str, str]:
    ua, _, _ = _resolve_sec_ua_policy(settings)
    return {
        "User-Agent": ua or "StockWatchboard/2.1 (hkfubase.com; contact=research@stockwatchboard.local)",
        "Accept-Encoding": "gzip",
        "Accept": "application/json",
    }


def _http_fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float = 10.0,
    retries: int = 1,
    domain_key: str | None = None,
    is_sec: bool = False,
) -> tuple[int, bytes]:
    parsed = urllib.parse.urlsplit(url)
    dom = (domain_key or parsed.netloc).lower()
    if _BREAKER.is_open(dom):
        raise RuntimeError(f"circuit_open:{dom}")

    hdrs = {
        "User-Agent": BROWSER_UA,
        "Accept": "*/*",
        "Accept-Encoding": "gzip",
    }
    if headers:
        hdrs.update(headers)

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        if is_sec:
            _SEC_LIMITER.acquire()
        req = urllib.request.Request(url, data=data, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                ce = (resp.headers.get("Content-Encoding") or "").lower()
                if ce == "gzip" or (len(raw) >= 2 and raw[:2] == b"\x1f\x8b"):
                    raw = gzip.decompress(raw)
                _BREAKER.record_success(dom)
                return int(resp.status), raw
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 429:
                _BREAKER.trip_immediately(dom, cooldown_sec=180.0)
                raise
            if exc.code in (400, 403, 404):
                raise
            if exc.code >= 500 and attempt >= retries:
                _BREAKER.record_failure(dom, threshold=3, cooldown_sec=90.0)
            if attempt < retries:
                time.sleep(0.25 * (attempt + 1))
        except Exception as exc:
            last_err = exc
            if "push2his.eastmoney.com" in dom or "finance.yahoo.com" in dom:
                _BREAKER.record_failure(dom, threshold=2, cooldown_sec=120.0)
                if _BREAKER.is_open(dom):
                    raise
            elif attempt >= retries:
                _BREAKER.record_failure(dom, threshold=3, cooldown_sec=90.0)
            if attempt < retries:
                time.sleep(0.2 * (attempt + 1))
    assert last_err is not None
    raise last_err


# ==============================================================================
# Windows Zero-Dependency DST Session Engine
# ==============================================================================


def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> dt.date:
    """Return the n-th occurrence (1-indexed) of weekday (Mon=0..Sun=6) in year-month."""
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    day = 1 + offset + (n - 1) * 7
    return dt.date(year, month, day)


def _is_us_eastern_dst(utc_dt: dt.datetime) -> bool:
    """Exact post-2007 US Eastern DST rule without tzdata dependency."""
    y = utc_dt.year
    # Starts 2nd Sunday in March at 02:00 EST = 07:00 UTC
    dst_start_date = _nth_weekday_of_month(y, 3, 6, 2)
    dst_start_utc = dt.datetime(y, 3, dst_start_date.day, 7, 0, 0, tzinfo=dt.timezone.utc)
    # Ends 1st Sunday in November at 02:00 EDT = 06:00 UTC
    dst_end_date = _nth_weekday_of_month(y, 11, 6, 1)
    dst_end_utc = dt.datetime(y, 11, dst_end_date.day, 6, 0, 0, tzinfo=dt.timezone.utc)
    return dst_start_utc <= utc_dt < dst_end_utc


def _is_fixed_holiday(market: str, local_date: dt.date) -> bool:
    md = (local_date.month, local_date.day)
    if md == (1, 1):
        return True
    if market == "CN":
        return md in ((5, 1), (10, 1), (10, 2), (10, 3))
    if market == "HK":
        return md in ((5, 1), (7, 1), (10, 1), (12, 25), (12, 26))
    if market == "US":
        return md in ((7, 4), (12, 25))
    return False


def compute_market_sessions(now_utc: dt.datetime | None = None) -> dict[str, dict[str, Any]]:
    """Compute CN / HK / US market sessions, DST offset, and elapsed session minutes."""
    utc_now = (now_utc or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)

    # CN (Asia/Shanghai, UTC+08:00)
    cn_dt = utc_now + dt.timedelta(hours=8)
    cn_d = cn_dt.date()
    cn_hm = cn_dt.hour * 60 + cn_dt.minute
    if cn_dt.weekday() >= 5 or _is_fixed_holiday("CN", cn_d):
        cn_state, cn_elapsed = "CLOSED", 0
    elif cn_hm < 9 * 60 + 15:
        cn_state, cn_elapsed = "CLOSED", 0
    elif cn_hm < 9 * 60 + 30:
        cn_state, cn_elapsed = "PRE", 0
    elif cn_hm < 11 * 60 + 30:
        cn_state, cn_elapsed = "OPEN", cn_hm - (9 * 60 + 30)
    elif cn_hm < 13 * 60:
        cn_state, cn_elapsed = "LUNCH", 120
    elif cn_hm < 15 * 60:
        cn_state, cn_elapsed = "OPEN", 120 + (cn_hm - 13 * 60)
    else:
        cn_state, cn_elapsed = "CLOSED", 240

    # HK (Asia/Hong_Kong, UTC+08:00)
    hk_dt = utc_now + dt.timedelta(hours=8)
    hk_d = hk_dt.date()
    hk_hm = hk_dt.hour * 60 + hk_dt.minute
    if hk_dt.weekday() >= 5 or _is_fixed_holiday("HK", hk_d):
        hk_state, hk_elapsed = "CLOSED", 0
    elif hk_hm < 9 * 60:
        hk_state, hk_elapsed = "CLOSED", 0
    elif hk_hm < 9 * 60 + 30:
        hk_state, hk_elapsed = "PRE", 0
    elif hk_hm < 12 * 60:
        hk_state, hk_elapsed = "OPEN", hk_hm - (9 * 60 + 30)
    elif hk_hm < 13 * 60:
        hk_state, hk_elapsed = "LUNCH", 150
    elif hk_hm < 16 * 60:
        hk_state, hk_elapsed = "OPEN", 150 + (hk_hm - 13 * 60)
    elif hk_hm < 16 * 60 + 10:
        hk_state, hk_elapsed = "POST", 330
    else:
        hk_state, hk_elapsed = "CLOSED", 330

    # US (America/New_York, UTC-04:00 DST / UTC-05:00 STD)
    us_dst = _is_us_eastern_dst(utc_now)
    us_offset_hrs = -4 if us_dst else -5
    us_dt = utc_now + dt.timedelta(hours=us_offset_hrs)
    us_d = us_dt.date()
    us_hm = us_dt.hour * 60 + us_dt.minute
    if us_dt.weekday() >= 5 or _is_fixed_holiday("US", us_d):
        us_state, us_elapsed = "CLOSED", 0
    elif us_hm < 4 * 60:
        us_state, us_elapsed = "CLOSED", 0
    elif us_hm < 9 * 60 + 30:
        us_state, us_elapsed = "PRE", 0
    elif us_hm < 16 * 60:
        us_state, us_elapsed = "OPEN", us_hm - (9 * 60 + 30)
    elif us_hm < 20 * 60:
        us_state, us_elapsed = "POST", 390
    else:
        us_state, us_elapsed = "CLOSED", 390

    return {
        "CN": {
            "tz": "Asia/Shanghai",
            "utcOffset": "+08:00",
            "isDst": False,
            "localDate": cn_d.isoformat(),
            "asOfLocal": cn_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "state": cn_state,
            "elapsedMinutes": int(cn_elapsed),
            "totalSessionMinutes": 240,
        },
        "HK": {
            "tz": "Asia/Hong_Kong",
            "utcOffset": "+08:00",
            "isDst": False,
            "localDate": hk_d.isoformat(),
            "asOfLocal": hk_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "state": hk_state,
            "elapsedMinutes": int(hk_elapsed),
            "totalSessionMinutes": 330,
        },
        "US": {
            "tz": "America/New_York",
            "utcOffset": "-04:00" if us_dst else "-05:00",
            "isDst": us_dst,
            "localDate": us_d.isoformat(),
            "asOfLocal": us_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "state": us_state,
            "elapsedMinutes": int(us_elapsed),
            "totalSessionMinutes": 390,
        },
    }


def _compute_last_bar_complete(last_date: str | None, market: str, sessions: dict[str, Any]) -> bool:
    if not last_date:
        return False
    sess = sessions.get(market) or {}
    local_date = sess.get("localDate") or ""
    if not local_date:
        return True
    if last_date < local_date:
        return True
    if last_date == local_date:
        state = sess.get("state")
        elapsed = int(sess.get("elapsedMinutes") or 0)
        total = int(sess.get("totalSessionMinutes") or 1)
        return state in ("CLOSED", "POST") and elapsed >= total
    return True


# ==============================================================================
# Symbol Registry (30-Day Cache) & Symbol Resolution
# ==============================================================================


def _load_registry() -> dict[str, Any]:
    global _REGISTRY_MEM
    with _REGISTRY_LOCK:
        if _REGISTRY_MEM is None:
            data = _read_json_file(REGISTRY_PATH)
            if isinstance(data, dict) and isinstance(data.get("symbols"), dict):
                _REGISTRY_MEM = data
            else:
                _REGISTRY_MEM = {"schemaVersion": SCHEMA_VERSION, "symbols": {}}
        return _REGISTRY_MEM


def _save_registry() -> None:
    with _REGISTRY_LOCK:
        if _REGISTRY_MEM is not None:
            _atomic_write_json(REGISTRY_PATH, _REGISTRY_MEM, compact=False)


def _registry_get(symbol: str, ttl_days: int = 30) -> dict[str, Any] | None:
    reg = _load_registry()
    with _REGISTRY_LOCK:
        entry = reg["symbols"].get(symbol)
        if not isinstance(entry, dict):
            return None
        ts = entry.get("updatedTs")
        if isinstance(ts, (int, float)) and (time.time() - ts) < ttl_days * 86400:
            return dict(entry)
    return None


def _registry_update(symbol: str, patch: dict[str, Any]) -> None:
    reg = _load_registry()
    with _REGISTRY_LOCK:
        cur = reg["symbols"].get(symbol)
        if not isinstance(cur, dict):
            cur = {}
        for k, v in patch.items():
            if v is not None:
                cur[k] = v
        cur["updatedTs"] = time.time()
        reg["symbols"][symbol] = cur


def _parse_canonical_syntax(raw_input: str) -> dict[str, Any]:
    """Pure offline syntax normalization supporting v2 canonical & v1 aliases."""
    raw = (raw_input or "").strip()
    if not raw:
        return {"valid": False, "error": "empty_input", "inputCode": raw}

    up = raw.upper().replace(" ", "")

    # 1. Explicit IDX or known index aliases
    if up.startswith("IDX:"):
        idx_code = up[4:].replace("_", "")
        canon = INDEX_ALIASES.get(idx_code, f"IDX:{idx_code}")
        if canon in BENCHMARK_CATALOG:
            info = dict(BENCHMARK_CATALOG[canon])
            return _build_resolved(info, raw, valid=True)
        # Try dynamic CN index e.g. IDX:SZ399001
        m_idx = re.match(r"^(SH|SZ)(\d{6})$", idx_code)
        if m_idx:
            ex, cd = m_idx.group(1), m_idx.group(2)
            em_mkt = "1" if ex == "SH" else "0"
            info = {
                "symbol": f"IDX:{ex}{cd}",
                "name": f"{ex}{cd}",
                "market": "CN",
                "exchange": "INDEX",
                "code": f"{ex}{cd}",
                "currency": "CNY",
                "eastmoneySecid": f"{em_mkt}.{cd}",
                "tencentCode": f"{ex.lower()}{cd}",
                "yahooSymbol": f"{cd}.{'SS' if ex == 'SH' else 'SZ'}",
            }
            return _build_resolved(info, raw, valid=True)
        return {"valid": False, "symbol": f"IDX:{idx_code}", "inputCode": raw, "error": "unknown_index"}

    if up in INDEX_ALIASES:
        canon = INDEX_ALIASES[up]
        return _build_resolved(dict(BENCHMARK_CATALOG[canon]), raw, valid=True)

    # 2. Eastmoney secid syntax: 1.600519, 0.300750, 116.00700, 105.AAPL, 106.BRK_B
    m_em = re.match(r"^(\d{1,3})\.([A-Z0-9._-]+)$", up)
    if m_em:
        mkt_id, cd = m_em.group(1), m_em.group(2)
        if mkt_id == "1" and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("SH", cd, raw)
        if mkt_id == "0" and re.match(r"^\d{6}$", cd):
            ex = "BJ" if cd.startswith(("4", "8", "92")) else "SZ"
            return _parse_cn_code(ex, cd, raw)
        if mkt_id == "116" and cd.isdigit():
            return _parse_hk_code(cd, raw)
        if mkt_id in ("105", "106", "107"):
            us_cd = cd.replace("_", ".").replace("-", ".")
            res = _parse_us_code(us_cd, raw)
            res["eastmoneySecid"] = f"{mkt_id}.{us_cd.replace('.', '_')}"
            res["exchange"] = {"105": "NASDAQ", "106": "NYSE", "107": "AMEX"}[mkt_id]
            return res

    # 3. Canonical {EXCHANGE}:{CODE}
    if ":" in up:
        ex, cd = up.split(":", 1)
        if ex in ("SH", "SSE") and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("SH", cd, raw)
        if ex in ("SZ", "SZSE") and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("SZ", cd, raw)
        if ex in ("BJ", "BSE") and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("BJ", cd, raw)
        if ex in ("HK", "HKEX") and cd.isdigit() and 1 <= len(cd) <= 5:
            return _parse_hk_code(cd, raw)
        if ex in ("US", "NASDAQ", "NYSE", "AMEX") and re.match(r"^[A-Z][A-Z0-9._-]{0,11}$", cd):
            us_cd = cd.replace("-", ".").replace("_", ".")
            return _parse_us_code(us_cd, raw)
        return {"valid": False, "symbol": up, "inputCode": raw, "error": "invalid_canonical_format"}

    # 4. Suffix aliases: 600519.SH / 600519.SS / 300750.SZ / 835185.BJ / 0700.HK / AAPL.US / AAPL.OQ / BRK.B.N
    m_suf = re.match(r"^([A-Z0-9._-]+)\.(SH|SS|SZ|BJ|HK|US|OQ|N|AM)$", up)
    if m_suf:
        cd, suf = m_suf.group(1), m_suf.group(2)
        if suf in ("SH", "SS") and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("SH", cd, raw)
        if suf == "SZ" and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("SZ", cd, raw)
        if suf == "BJ" and re.match(r"^\d{6}$", cd):
            return _parse_cn_code("BJ", cd, raw)
        if suf == "HK" and cd.isdigit() and 1 <= len(cd) <= 5:
            return _parse_hk_code(cd, raw)
        if suf in ("US", "OQ", "N", "AM"):
            us_cd = cd.replace("-", ".").replace("_", ".")
            res = _parse_us_code(us_cd, raw)
            if suf == "OQ":
                res["exchange"] = "NASDAQ"
                res["eastmoneySecid"] = f"105.{us_cd.replace('.', '_')}"
            elif suf == "N":
                res["exchange"] = "NYSE"
                res["eastmoneySecid"] = f"106.{us_cd.replace('.', '_')}"
            elif suf == "AM":
                res["exchange"] = "AMEX"
                res["eastmoneySecid"] = f"107.{us_cd.replace('.', '_')}"
            return res

    # 5. Prefix aliases: sh600519 / sz300750 / bj835185 / hk700 / usAAPL / usBRK.B
    m_pre_cn = re.match(r"^(SH|SZ|BJ)(\d{6})$", up)
    if m_pre_cn:
        return _parse_cn_code(m_pre_cn.group(1), m_pre_cn.group(2), raw)

    m_pre_hk = re.match(r"^HK(\d{1,5})$", up)
    if m_pre_hk:
        return _parse_hk_code(m_pre_hk.group(1), raw)

    if raw.lower().startswith("us") and len(raw) >= 3 and raw[2].isalpha():
        us_cd = up[2:].replace("-", ".").replace("_", ".")
        if re.match(r"^[A-Z][A-Z0-9.]{0,11}$", us_cd):
            return _parse_us_code(us_cd, raw)

    # 6. Pure 6-digit CN code
    if re.match(r"^\d{6}$", up):
        if up.startswith(("6", "5", "900")):
            return _parse_cn_code("SH", up, raw)
        if up.startswith(("4", "8", "92")):
            return _parse_cn_code("BJ", up, raw)
        return _parse_cn_code("SZ", up, raw)

    # 7. Pure 1-5 digit HK code
    if re.match(r"^\d{1,5}$", up):
        return _parse_hk_code(up, raw)

    # 8. Pure US ticker (e.g., AAPL, BRK.B, BRK-B)
    us_cd = up.replace("-", ".").replace("_", ".")
    if re.match(r"^[A-Z][A-Z0-9.]{0,11}$", us_cd):
        return _parse_us_code(us_cd, raw)

    return {"valid": False, "symbol": None, "inputCode": raw, "error": "unrecognized_symbol"}


def _parse_cn_code(ex: str, code: str, raw: str) -> dict[str, Any]:
    symbol = f"{ex}:{code}"
    em_mkt = "1" if ex == "SH" else "0"
    exchange = {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}[ex]
    y_suf = "SS" if ex == "SH" else ("SZ" if ex == "SZ" else "BJ")

    # Asset type & board type
    asset_type = "EQUITY"
    if (ex == "SH" and code.startswith("508")) or (ex == "SZ" and code.startswith("180")):
        asset_type = "REIT"
    elif (ex == "SH" and code.startswith(("51", "56", "58", "50"))) or (
        ex == "SZ" and code.startswith(("159", "16"))
    ):
        asset_type = "ETF"

    if ex == "BJ":
        board_type = "BSE"
    elif ex == "SH" and code.startswith(("688", "689", "588")):
        board_type = "STAR"
    elif ex == "SZ" and code.startswith(("300", "301")):
        board_type = "GEM"
    else:
        board_type = "MAIN"

    return {
        "symbol": symbol,
        "inputCode": raw,
        "valid": True,
        "market": "CN",
        "exchange": exchange,
        "code": code,
        "eastmoneySecid": f"{em_mkt}.{code}",
        "tencentCode": f"{ex.lower()}{code}",
        "yahooSymbol": f"{code}.{y_suf}",
        "assetType": asset_type,
        "boardType": board_type,
        "currency": "CNY",
        "benchmarkSymbol": "IDX:SH000300",
        "name": None,
        "boardLot": 100,
        "cik": None,
        "cninfoOrgId": None,
        "error": None,
    }


def _parse_hk_code(code: str, raw: str) -> dict[str, Any]:
    cd5 = code.zfill(5)
    symbol = f"HK:{cd5}"
    asset_type = "EQUITY"
    if cd5 in KNOWN_HK_ETFS:
        asset_type = "ETF"
    elif cd5 in KNOWN_HK_REITS:
        asset_type = "REIT"
    y_cd = cd5[1:] if cd5.startswith("0") else cd5
    return {
        "symbol": symbol,
        "inputCode": raw,
        "valid": True,
        "market": "HK",
        "exchange": "HKEX",
        "code": cd5,
        "eastmoneySecid": f"116.{cd5}",
        "tencentCode": f"hk{cd5}",
        "yahooSymbol": f"{y_cd}.HK",
        "assetType": asset_type,
        "boardType": "HK_MAIN",
        "currency": "HKD",
        "benchmarkSymbol": "IDX:HKHSI",
        "name": None,
        "boardLot": None,
        "cik": None,
        "cninfoOrgId": None,
        "error": None,
    }


def _parse_us_code(code: str, raw: str) -> dict[str, Any]:
    symbol = f"US:{code}"
    asset_type = "EQUITY"
    if code in KNOWN_US_ETFS:
        asset_type = "ETF"
    elif code in KNOWN_US_ADRS:
        asset_type = "ADR"
    return {
        "symbol": symbol,
        "inputCode": raw,
        "valid": True,
        "market": "US",
        "exchange": "US",
        "code": code,
        "eastmoneySecid": None,
        "tencentCode": f"us{code}",
        "yahooSymbol": code.replace(".", "-"),
        "assetType": asset_type,
        "boardType": "US_REGULAR",
        "currency": "USD",
        "benchmarkSymbol": "IDX:USSPX",
        "name": None,
        "boardLot": 1,
        "cik": None,
        "cninfoOrgId": None,
        "error": None,
    }


def _build_resolved(info: dict[str, Any], raw: str, valid: bool) -> dict[str, Any]:
    return {
        "symbol": info["symbol"],
        "inputCode": raw,
        "valid": valid,
        "market": info["market"],
        "exchange": info.get("exchange", "INDEX"),
        "code": info["code"],
        "eastmoneySecid": info.get("eastmoneySecid"),
        "tencentCode": info.get("tencentCode"),
        "yahooSymbol": info.get("yahooSymbol"),
        "assetType": "INDEX",
        "boardType": "INDEX",
        "currency": info["currency"],
        "benchmarkSymbol": info["symbol"],
        "name": info.get("name"),
        "boardLot": None,
        "cik": None,
        "cninfoOrgId": None,
        "error": None,
    }


def _probe_us_secids_batch(us_codes: list[str], timeout: float) -> dict[str, dict[str, Any]]:
    """Zero-token batch probe of Eastmoney 105/106/107 markets for US symbols."""
    out: dict[str, dict[str, Any]] = {}
    if not us_codes:
        return out
    candidates: list[str] = []
    code_by_em: dict[str, str] = {}
    for code in us_codes:
        em_cd = code.replace(".", "_")
        code_by_em[em_cd.upper()] = code
        for mkt in ("105", "106", "107"):
            candidates.append(f"{mkt}.{em_cd}")

    mkt_to_ex = {105: "NASDAQ", 106: "NYSE", 107: "AMEX"}
    for i in range(0, len(candidates), 30):
        chunk = candidates[i:i + 30]
        url = (
            "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
            f"&secids={','.join(chunk)}&fields=f2,f12,f13,f14,f100"
        )
        try:
            _, raw = _http_fetch(
                url, headers={"Referer": "https://quote.eastmoney.com/"}, timeout=timeout
            )
            diffs = (json.loads(raw.decode("utf-8")).get("data") or {}).get("diff") or []
            for item in diffs:
                f12 = _clean_str(item.get("f12"))
                f13 = _clean_int(item.get("f13"))
                f14 = _clean_str(item.get("f14"))
                f2 = _clean_num(item.get("f2"))
                if not f12 or f13 not in mkt_to_ex or (f2 is None and f14 is None):
                    continue
                orig = code_by_em.get(f12.upper(), f12.replace("_", "."))
                if orig not in out:
                    out[orig] = {
                        "eastmoneySecid": f"{f13}.{f12}",
                        "exchange": mkt_to_ex[f13],
                        "name": f14,
                        "industry": _clean_str(item.get("f100")),
                    }
        except Exception:
            continue
    return out


def _load_sec_tickers(settings: dict[str, Any] | None, allow_network: bool = True) -> dict[str, str]:
    """Load SEC ticker -> 10-digit CIK mapping (cached 7 days)."""
    global _SEC_TICKERS_MEM
    if _sec_config_required(settings):
        return {}
    with _SEC_TICKERS_LOCK:
        if _SEC_TICKERS_MEM is not None:
            return _SEC_TICKERS_MEM
        if _is_fresh(SEC_TICKERS_PATH, 7 * 86400):
            cached = _read_json_file(SEC_TICKERS_PATH)
            if isinstance(cached, dict) and cached:
                _SEC_TICKERS_MEM = cached
                return _SEC_TICKERS_MEM

    if not allow_network:
        cached = _read_json_file(SEC_TICKERS_PATH)
        return cached if isinstance(cached, dict) else {}

    timeout = _get_data_cfg(settings)["timeoutSec"]
    try:
        _, raw = _http_fetch(
            "https://www.sec.gov/files/company_tickers.json",
            headers=_sec_headers(settings),
            timeout=timeout,
            is_sec=True,
        )
        data = json.loads(raw.decode("utf-8"))
        mapping: dict[str, str] = {}
        for item in data.values():
            tk = str(item.get("ticker") or "").upper().strip()
            cik = item.get("cik_str")
            if tk and cik is not None:
                cik10 = str(int(cik)).zfill(10)
                mapping[tk] = cik10
                # Also map dot variant BRK.B <-> BRK-B
                if "-" in tk:
                    mapping[tk.replace("-", ".")] = cik10
        with _SEC_TICKERS_LOCK:
            _SEC_TICKERS_MEM = mapping
            _atomic_write_json(SEC_TICKERS_PATH, mapping, compact=True)
        return mapping
    except Exception:
        cached = _read_json_file(SEC_TICKERS_PATH)
        return cached if isinstance(cached, dict) else {}


def _fetch_hk_board_lot_em(code5: str, timeout: float) -> int | None:
    qs = urllib.parse.urlencode({
        "reportName": "RPT_HKF10_INFO_SECURITYINFO",
        "columns": "SECUCODE,TRADE_UNIT",
        "filter": f'(SECUCODE="{code5}.HK")',
        "pageSize": 1,
        "source": "WEB",
        "client": "WEB",
    })
    url = f"https://datacenter-web.eastmoney.com/api/data/v1/get?{qs}"
    try:
        _, raw = _http_fetch(
            url, headers={"Referer": "https://emweb.securities.eastmoney.com/"}, timeout=timeout
        )
        rows = (json.loads(raw.decode("utf-8")).get("result") or {}).get("data") or []
        if rows:
            lot = _clean_int(rows[0].get("TRADE_UNIT"))
            if lot and lot > 0:
                return lot
    except Exception:
        pass
    return None


def resolve_symbol(raw_input: str, settings: dict, allow_network: bool = True) -> dict:
    """Resolve raw stock/ETF/index input into canonical {EXCHANGE}:{CODE} & routing metadata."""
    _ensure_cache_dirs()
    res = _parse_canonical_syntax(raw_input)
    if not res.get("valid") or not res.get("symbol"):
        return {
            "symbol": res.get("symbol"),
            "inputCode": str(raw_input or ""),
            "valid": False,
            "market": None,
            "exchange": None,
            "code": None,
            "eastmoneySecid": None,
            "tencentCode": None,
            "yahooSymbol": None,
            "assetType": None,
            "boardType": None,
            "currency": None,
            "benchmarkSymbol": None,
            "name": None,
            "boardLot": None,
            "cik": None,
            "cninfoOrgId": None,
            "error": res.get("error") or "invalid_symbol",
        }

    sym = res["symbol"]
    cached = _registry_get(sym)
    if cached:
        for k in ("eastmoneySecid", "exchange", "name", "boardLot", "cik", "cninfoOrgId", "assetType"):
            if cached.get(k) is not None and (res.get(k) is None or k in ("exchange", "name", "boardLot", "cik", "cninfoOrgId")):
                res[k] = cached[k]

    cfg = _get_data_cfg(settings)
    if allow_network and res["assetType"] != "INDEX":
        updated: dict[str, Any] = {}
        if res["market"] == "US":
            if not res.get("eastmoneySecid"):
                probed = _probe_us_secids_batch([res["code"]], cfg["timeoutSec"])
                hit = probed.get(res["code"])
                if hit:
                    res["eastmoneySecid"] = hit["eastmoneySecid"]
                    res["exchange"] = hit["exchange"]
                    if hit.get("name"):
                        res["name"] = hit["name"]
                    updated.update(hit)
                else:
                    # Verify against Tencent before declaring invalid
                    tq = _fetch_tencent_quotes_batch([(sym, res["tencentCode"], "US", res["assetType"])], cfg["timeoutSec"])
                    if sym not in tq:
                        res["valid"] = False
                        res["error"] = "symbol_not_found"
            if res["valid"] and not res.get("cik") and res["assetType"] != "ETF":
                sec_map = _load_sec_tickers(settings, allow_network=True)
                cik = sec_map.get(res["code"]) or sec_map.get(res["code"].replace(".", "-"))
                if cik:
                    res["cik"] = cik
                    updated["cik"] = cik
        elif res["market"] == "HK":
            if res.get("boardLot") is None:
                lot = _fetch_hk_board_lot_em(res["code"], cfg["timeoutSec"])
                if lot:
                    res["boardLot"] = lot
                    updated["boardLot"] = lot
        if updated:
            _registry_update(sym, updated)
            _save_registry()

    return res


# ==============================================================================
# FX Rates & 10-Year FX History (Frankfurter + Fallbacks + Zero-Request prevMatrix)
# ==============================================================================


def _build_fx_matrix(usd_cny: float, usd_hkd: float) -> dict[str, dict[str, float]]:
    hkd_cny = usd_cny / usd_hkd
    return {
        "USD": {"USD": 1.0, "CNY": round(usd_cny, 6), "HKD": round(usd_hkd, 6)},
        "CNY": {"USD": round(1.0 / usd_cny, 6), "CNY": 1.0, "HKD": round(usd_hkd / usd_cny, 6)},
        "HKD": {"USD": round(1.0 / usd_hkd, 6), "CNY": round(hkd_cny, 6), "HKD": 1.0},
    }


def _derive_fx_rates_from_history(fx_hist: dict[str, Any], today_str: str | None = None) -> dict[str, Any]:
    """Zero-request derivation of fxRates.matrix and strict date < asOfDate prevMatrix."""
    series = fx_hist.get("series") or []
    today = today_str or dt.datetime.now(dt.timezone.utc).date().isoformat()
    eligible = [p for p in series if p.get("date") and p["date"] <= today]
    if not eligible:
        eligible = list(series)
    if not eligible:
        fallback_m = _build_fx_matrix(7.20, 7.80)
        return {
            "base": "USD",
            "asOfDate": None,
            "prevDate": None,
            "source": "fallback_static",
            "isStale": True,
            "matrix": fallback_m,
            "prevMatrix": fallback_m,
        }

    latest = eligible[-1]
    as_of = latest["date"]
    prev_candidates = [p for p in eligible if p["date"] < as_of]
    prev = prev_candidates[-1] if prev_candidates else latest

    return {
        "base": "USD",
        "asOfDate": as_of,
        "prevDate": prev["date"],
        "source": fx_hist.get("source") or "frankfurter",
        "isStale": bool(fx_hist.get("isStale", False)),
        "matrix": _build_fx_matrix(float(latest["USD_CNY"]), float(latest["USD_HKD"])),
        "prevMatrix": _build_fx_matrix(float(prev["USD_CNY"]), float(prev["USD_HKD"])),
    }


def _fetch_fx_snapshot_fallback(timeout: float) -> tuple[str, str, float, float] | None:
    """L2 FX snapshot fallback: open.er-api.com -> Eastmoney push2 stock/get."""
    # Try open.er-api.com
    try:
        _, raw = _http_fetch("https://open.er-api.com/v6/latest/USD", timeout=timeout)
        d = json.loads(raw.decode("utf-8"))
        rates = d.get("rates") or {}
        cny = _clean_num(rates.get("CNY"))
        hkd = _clean_num(rates.get("HKD"))
        if cny and hkd and cny > 0 and hkd > 0:
            as_of = dt.datetime.now(dt.timezone.utc).date().isoformat()
            return ("open_er_api", as_of, cny, hkd)
    except Exception:
        pass

    # Try Eastmoney FX snapshot
    try:
        _, raw1 = _http_fetch(
            "https://push2.eastmoney.com/api/qt/stock/get?secid=133.USDCNH&fltt=2&invt=2&fields=f43,f60",
            headers={"Referer": "https://quote.eastmoney.com/"},
            timeout=timeout,
        )
        _, raw2 = _http_fetch(
            "https://push2.eastmoney.com/api/qt/stock/get?secid=119.USDHKD&fltt=2&invt=2&fields=f43,f60",
            headers={"Referer": "https://quote.eastmoney.com/"},
            timeout=timeout,
        )
        d1 = json.loads(raw1.decode("utf-8")).get("data") or {}
        d2 = json.loads(raw2.decode("utf-8")).get("data") or {}
        cny = _clean_num(d1.get("f43")) or _clean_num(d1.get("f60"))
        hkd = _clean_num(d2.get("f43")) or _clean_num(d2.get("f60"))
        if cny and hkd and cny > 0 and hkd > 0:
            as_of = dt.datetime.now(dt.timezone.utc).date().isoformat()
            return ("eastmoney_fx", as_of, cny, hkd)
    except Exception:
        pass
    return None


def fetch_fx_history(
    settings: dict,
    start_date: str | None = None,
    end_date: str | None = None,
    allow_cache: bool = True,
) -> dict:
    """Fetch 10-year USD/CNY/HKD FX history from Frankfurter (with cache & fallback)."""
    _ensure_cache_dirs()
    cfg = _get_data_cfg(settings)
    today = dt.datetime.now(dt.timezone.utc).date()
    end_d = end_date or today.isoformat()
    start_d = start_date or dt.date(today.year - 10, today.month, min(today.day, 28)).isoformat()

    # Check cache
    cached = _read_json_file(FX_HISTORY_PATH)
    if allow_cache and isinstance(cached, dict) and cached.get("series"):
        if _is_fresh(FX_HISTORY_PATH, 12 * 3600):
            c_start = cached.get("startDate") or "9999-99-99"
            if c_start <= start_d:
                filtered = [p for p in cached["series"] if start_d <= p["date"] <= end_d]
                if filtered:
                    return {
                        "source": cached.get("source") or "frankfurter",
                        "base": "USD",
                        "startDate": filtered[0]["date"],
                        "endDate": filtered[-1]["date"],
                        "isStale": False,
                        "series": filtered,
                    }

    # Fetch live from Frankfurter v1 -> frankfurter.app
    urls = [
        ("frankfurter", f"https://api.frankfurter.dev/v1/{start_d}..{end_d}?base=USD&symbols=CNY,HKD"),
        ("frankfurter_app", f"https://api.frankfurter.app/{start_d}..{end_d}?from=USD&to=CNY,HKD"),
    ]
    for src_name, url in urls:
        try:
            _, raw = _http_fetch(url, timeout=cfg["timeoutSec"], retries=1)
            payload = json.loads(raw.decode("utf-8"))
            rates = payload.get("rates") or {}
            series: list[dict[str, Any]] = []
            for d_str in sorted(rates.keys()):
                rec = rates[d_str]
                if not isinstance(rec, dict):
                    continue
                cny = _clean_num(rec.get("CNY"))
                hkd = _clean_num(rec.get("HKD"))
                if cny and hkd and cny > 0 and hkd > 0:
                    series.append({
                        "date": d_str,
                        "USD_CNY": round(cny, 6),
                        "USD_HKD": round(hkd, 6),
                        "HKD_CNY": round(cny / hkd, 6),
                    })
            if series:
                result = {
                    "source": src_name,
                    "base": "USD",
                    "startDate": series[0]["date"],
                    "endDate": series[-1]["date"],
                    "isStale": False,
                    "series": series,
                }
                # Cache if full range (no narrow custom start_date)
                if start_date is None:
                    _atomic_write_json(FX_HISTORY_PATH, result, compact=True)
                return result
        except Exception:
            continue

    # L2 snapshot fallback + merge with stale cache if present
    snap = _fetch_fx_snapshot_fallback(cfg["timeoutSec"])
    if isinstance(cached, dict) and cached.get("series"):
        series = list(cached["series"])
        if snap:
            src_name, as_of, cny, hkd = snap
            if not series or series[-1]["date"] < as_of:
                series.append({
                    "date": as_of,
                    "USD_CNY": round(cny, 6),
                    "USD_HKD": round(hkd, 6),
                    "HKD_CNY": round(cny / hkd, 6),
                })
        filtered = [p for p in series if start_d <= p["date"] <= end_d] or series
        return {
            "source": snap[0] if snap else (cached.get("source") or "cache"),
            "base": "USD",
            "startDate": filtered[0]["date"],
            "endDate": filtered[-1]["date"],
            "isStale": snap is None,
            "series": filtered,
        }

    if snap:
        src_name, as_of, cny, hkd = snap
        pt = {
            "date": as_of,
            "USD_CNY": round(cny, 6),
            "USD_HKD": round(hkd, 6),
            "HKD_CNY": round(cny / hkd, 6),
        }
        return {
            "source": src_name,
            "base": "USD",
            "startDate": as_of,
            "endDate": as_of,
            "isStale": False,
            "series": [pt],
        }

    return {
        "source": "unavailable",
        "base": "USD",
        "startDate": None,
        "endDate": None,
        "isStale": True,
        "series": [],
    }


# ==============================================================================
# Batch Realtime Quotes (Eastmoney L1 + Tencent L2 + Single/Yahoo/Cache L3)
# ==============================================================================


def _empty_quote(currency: str, market_state: str, board_lot: int | None, status: str = "error") -> dict[str, Any]:
    return {
        "price": None,
        "prevClose": None,
        "open": None,
        "high": None,
        "low": None,
        "change": None,
        "pct": None,
        "volume": None,
        "amount": None,
        "currency": currency,
        "boardLot": board_lot,
        "turnover": None,
        "volRatio": None,
        "peTtm": None,
        "peType": None,
        "pb": None,
        "totalCap": None,
        "floatCap": None,
        "quoteTime": None,
        "marketState": market_state,
        "extendedHours": None,
        "source": "none",
        "status": status,
        "isStale": False,
    }


def _fetch_eastmoney_quotes_batch(
    targets: list[tuple[str, str, str, str]],  # (symbol, secid, market, assetType)
    sessions: dict[str, Any],
    timeout: float,
    max_workers: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """L1 Batch Eastmoney ulist.np/get (<=30 per batch). Returns (quotes_by_sym, meta_extras)."""
    quotes: dict[str, dict[str, Any]] = {}
    extras: dict[str, dict[str, Any]] = {}
    valid_targets = [t for t in targets if t[1]]
    if not valid_targets:
        return quotes, extras

    secid_to_meta = {t[1].upper(): t for t in valid_targets}
    chunks = [valid_targets[i:i + 30] for i in range(0, len(valid_targets), 30)]

    def _run_chunk(chunk: list[tuple[str, str, str, str]]) -> list[dict[str, Any]]:
        secids = ",".join(t[1] for t in chunk)
        url = (
            "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
            f"&secids={secids}"
            "&fields=f2,f3,f4,f5,f6,f8,f9,f10,f12,f13,f14,f15,f16,f17,f18,f20,f21,f23,f100,f148,f292"
        )
        _, raw = _http_fetch(
            url, headers={"Referer": "https://quote.eastmoney.com/"}, timeout=timeout, retries=1
        )
        return (json.loads(raw.decode("utf-8")).get("data") or {}).get("diff") or []

    results: list[dict[str, Any]] = []
    if len(chunks) == 1:
        try:
            results = _run_chunk(chunks[0])
        except Exception:
            results = []
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(chunks))) as ex:
            futs = [ex.submit(_run_chunk, ch) for ch in chunks]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    results.extend(fut.result())
                except Exception:
                    pass

    for item in results:
        f12 = _clean_str(item.get("f12"))
        f13 = _clean_int(item.get("f13"))
        if not f12 or f13 is None:
            continue
        key = f"{f13}.{f12}".upper()
        meta = secid_to_meta.get(key)
        if not meta:
            continue
        sym, _, market, asset_type = meta
        price = _clean_num(item.get("f2"))
        prev_close = _clean_num(item.get("f18"))
        # Suspended CN stock may have f2 == '-' while prevClose exists
        if price is None and prev_close is None:
            continue
        eff_price = price if price is not None else prev_close

        raw_vol = _clean_num(item.get("f5"))
        # CN volume f5 is in lots (手) -> *100 to shares (股); HK/US f5 is already shares (股)
        if raw_vol is not None:
            vol_shares = int(round(raw_vol * 100)) if market == "CN" else int(round(raw_vol))
        else:
            vol_shares = None

        amount = _clean_num(item.get("f6"))
        pe_val = _clean_num(item.get("f9"))
        pb_val = _clean_num(item.get("f23"))
        total_cap = _clean_num(item.get("f20"))
        float_cap = _clean_num(item.get("f21"))
        if total_cap is not None and total_cap <= 0:
            total_cap = None
        if float_cap is not None and float_cap <= 0:
            float_cap = None

        change = _clean_num(item.get("f4"))
        pct = _clean_num(item.get("f3"))
        if change is None and eff_price is not None and prev_close is not None:
            change = round(eff_price - prev_close, 4)
        if pct is None and change is not None and prev_close and prev_close > 0:
            pct = round(change / prev_close * 100.0, 4)

        sess = sessions.get(market) or {}
        currency = {"CN": "CNY", "HK": "HKD", "US": "USD"}[market]
        board_lot = 100 if (market == "CN" and asset_type != "INDEX") else (
            1 if (market == "US" and asset_type != "INDEX") else None
        )

        quotes[sym] = {
            "price": eff_price,
            "prevClose": prev_close,
            "open": _clean_num(item.get("f17")),
            "high": _clean_num(item.get("f15")),
            "low": _clean_num(item.get("f16")),
            "change": change,
            "pct": pct,
            "volume": vol_shares,
            "amount": amount,
            "currency": currency,
            "boardLot": board_lot,
            "turnover": _clean_num(item.get("f8")),
            "volRatio": _clean_num(item.get("f10")),
            "peTtm": pe_val if asset_type not in ("ETF", "INDEX") else None,
            "peType": "TTM" if (pe_val is not None and asset_type not in ("ETF", "INDEX")) else None,
            "pb": pb_val if asset_type not in ("ETF", "INDEX") else None,
            "totalCap": total_cap,
            "floatCap": float_cap,
            "quoteTime": sess.get("asOfLocal"),
            "marketState": sess.get("state") or "CLOSED",
            "extendedHours": None,
            "source": "eastmoney",
            "status": "ok",
            "isStale": False,
        }
        extras[sym] = {
            "name": _clean_str(item.get("f14")),
            "industry": _clean_str(item.get("f100")),
            "f148": _clean_int(item.get("f148")),
            "f292": _clean_int(item.get("f292")),
        }

    return quotes, extras


def _format_tencent_time(raw_ts: str | None) -> str | None:
    s = _clean_str(raw_ts)
    if not s:
        return None
    if re.match(r"^\d{14}$", s):
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]} {s[8:10]}:{s[10:12]}:{s[12:14]}"
    return s.replace("/", "-")


def _fetch_tencent_quotes_batch(
    targets: list[tuple[str, str, str, str]],  # (symbol, tencentCode, market, assetType)
    timeout: float,
    sessions: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """L2 Batch Tencent qt.gtimg.cn (<=40 per batch, GBK). Returns symbol -> {quote, meta}."""
    out: dict[str, dict[str, Any]] = {}
    valid = [t for t in targets if t[1]]
    if not valid:
        return out
    code_to_meta = {t[1].lower(): t for t in valid}

    for i in range(0, len(valid), 40):
        chunk = valid[i:i + 40]
        q_str = ",".join(t[1] for t in chunk)
        try:
            _, raw = _http_fetch(f"https://qt.gtimg.cn/q={q_str}", timeout=timeout, retries=1)
            text = raw.decode("gbk", errors="replace")
        except Exception:
            continue

        for line in text.strip().splitlines():
            if "=" not in line:
                continue
            lhs, _, rhs = line.partition("=")
            tcode = lhs.strip().removeprefix("v_").lower()
            meta = code_to_meta.get(tcode)
            if not meta:
                continue
            sym, _, market, asset_type = meta
            body = rhs.strip().rstrip(";").strip('"')
            if not body:
                continue
            vals = body.split("~")
            if len(vals) < 35:
                continue

            price = _clean_num(vals[3])
            prev_close = _clean_num(vals[4])
            if price is None or (price == 0 and (prev_close is None or prev_close == 0)):
                continue
            if price == 0 and prev_close:
                price = prev_close

            name = _clean_str(vals[1])
            open_p = _clean_num(vals[5])
            change = _clean_num(vals[31])
            pct = _clean_num(vals[32])
            high_p = _clean_num(vals[33])
            low_p = _clean_num(vals[34])
            q_time = _format_tencent_time(vals[30])

            vol_shares: int | None = None
            amount: float | None = None
            turnover: float | None = None
            pe_ttm: float | None = None
            pb: float | None = None
            vol_ratio: float | None = None
            total_cap: float | None = None
            float_cap: float | None = None
            board_lot: int | None = None
            adr_ratio: str | None = None
            sub_type: str | None = None

            if market == "CN":
                raw_v = _clean_num(vals[6])
                vol_shares = int(round(raw_v * 100)) if raw_v is not None else None
                # vals[35] has "price/vol_shou/amount_yuan"
                if len(vals) > 35 and "/" in vals[35]:
                    parts = vals[35].split("/")
                    if len(parts) >= 3:
                        amount = _clean_num(parts[2])
                if amount is None and len(vals) > 37:
                    amt_wan = _clean_num(vals[37])
                    amount = amt_wan * 10000.0 if amt_wan is not None else None
                turnover = _clean_num(vals[38]) if len(vals) > 38 else None
                pe_ttm = (
                    (_clean_num(vals[53]) if len(vals) > 53 else None)
                    or (_clean_num(vals[39]) if len(vals) > 39 else None)
                )
                fc_yi = _clean_num(vals[44]) if len(vals) > 44 else None
                tc_yi = _clean_num(vals[45]) if len(vals) > 45 else None
                float_cap = fc_yi * 1e8 if (fc_yi and fc_yi > 0) else None
                total_cap = tc_yi * 1e8 if (tc_yi and tc_yi > 0) else None
                pb = _clean_num(vals[46]) if len(vals) > 46 else None
                vol_ratio = _clean_num(vals[49]) if len(vals) > 49 else None
                board_lot = 100 if asset_type != "INDEX" else None
                sub_type = _clean_str(vals[61]) if len(vals) > 61 else None

            elif market == "HK":
                raw_v = _clean_num(vals[6])
                if asset_type == "INDEX":
                    # HK index vals[37] is in 万 HKD
                    amt_wan = _clean_num(vals[37]) if len(vals) > 37 else None
                    amount = amt_wan * 10000.0 if amt_wan is not None else None
                    vol_shares = None
                else:
                    vol_shares = int(round(raw_v)) if raw_v is not None else None
                    amount = _clean_num(vals[37]) if len(vals) > 37 else None
                fc_yi = _clean_num(vals[44]) if len(vals) > 44 else None
                tc_yi = _clean_num(vals[45]) if len(vals) > 45 else None
                float_cap = fc_yi * 1e8 if (fc_yi and fc_yi > 0) else None
                total_cap = tc_yi * 1e8 if (tc_yi and tc_yi > 0) else None
                pe_ttm = (
                    (_clean_num(vals[57]) if len(vals) > 57 else None)
                    or (_clean_num(vals[39]) if len(vals) > 39 else None)
                )
                if pe_ttm == 0:
                    pe_ttm = None
                pb = _clean_num(vals[58]) if len(vals) > 58 else None
                if pb == 0:
                    pb = None
                turnover = _clean_num(vals[59]) if len(vals) > 59 else None
                if turnover == 0 and asset_type == "INDEX":
                    turnover = None
                lot_val = _clean_int(vals[60]) if len(vals) > 60 else None
                board_lot = lot_val if (lot_val and lot_val > 0 and asset_type != "INDEX") else None
                sub_type = _clean_str(vals[63]) if len(vals) > 63 else None

            elif market == "US":
                raw_v = _clean_num(vals[6])
                vol_shares = int(round(raw_v)) if raw_v is not None else None
                amount = _clean_num(vals[37]) if len(vals) > 37 else None
                turnover = _clean_num(vals[38]) if len(vals) > 38 else None
                pe_ttm = _clean_num(vals[39]) if len(vals) > 39 else None
                adr_ratio = _clean_str(vals[42]) if len(vals) > 42 else None
                fc_yi = _clean_num(vals[44]) if len(vals) > 44 else None
                tc_yi = _clean_num(vals[45]) if len(vals) > 45 else None
                float_cap = fc_yi * 1e8 if (fc_yi and fc_yi > 0) else None
                total_cap = tc_yi * 1e8 if (tc_yi and tc_yi > 0) else None
                pb = _clean_num(vals[51]) if len(vals) > 51 else None
                sub_type = _clean_str(vals[56]) if len(vals) > 56 else None
                vol_ratio = _clean_num(vals[64]) if len(vals) > 64 else None
                board_lot = 1 if asset_type != "INDEX" else None

            sess = (sessions or {}).get(market) or {}
            currency = {"CN": "CNY", "HK": "HKD", "US": "USD"}[market]
            is_etf_or_idx = asset_type in ("ETF", "INDEX") or sub_type == "GP-FUND"
            q_obj = {
                "price": price,
                "prevClose": prev_close,
                "open": open_p if (open_p and open_p > 0) else None,
                "high": high_p if (high_p and high_p > 0) else None,
                "low": low_p if (low_p and low_p > 0) else None,
                "change": change,
                "pct": pct,
                "volume": vol_shares,
                "amount": amount if (amount and amount > 0) else None,
                "currency": currency,
                "boardLot": board_lot,
                "turnover": turnover,
                "volRatio": vol_ratio,
                "peTtm": pe_ttm if not is_etf_or_idx else None,
                "peType": "TTM" if (pe_ttm is not None and not is_etf_or_idx) else None,
                "pb": pb if not is_etf_or_idx else None,
                "totalCap": total_cap,
                "floatCap": float_cap,
                "quoteTime": q_time or sess.get("asOfLocal"),
                "marketState": sess.get("state") or "CLOSED",
                "extendedHours": None,
                "source": "tencent",
                "status": "ok",
                "isStale": False,
            }
            out[sym] = {
                "quote": q_obj,
                "name": name,
                "boardLot": board_lot,
                "adrRatio": adr_ratio,
                "subType": sub_type,
                "enName": _clean_str(vals[46]) if (market in ("HK", "US") and len(vals) > 46) else None,
            }
    return out


def _fetch_us_extended_hours(
    symbol: str, yahoo_sym: str, secid: str | None, regular_price: float | None, us_state: str, timeout: float
) -> dict[str, Any] | None:
    """Fetch US pre/post-market quote ONLY during US PRE/POST sessions (fails fast on 429)."""
    if us_state not in ("PRE", "POST"):
        return None
    # L1: Yahoo v8
    if yahoo_sym and not _BREAKER.is_open("query1.finance.yahoo.com"):
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(yahoo_sym)}"
            "?includePrePost=true&interval=1m&range=1d"
        )
        try:
            _, raw = _http_fetch(url, headers={"Referer": "https://finance.yahoo.com/"}, timeout=min(timeout, 6.0), retries=0)
            res = ((json.loads(raw.decode("utf-8")).get("chart") or {}).get("result") or [None])[0]
            meta = (res or {}).get("meta") or {}
            if us_state == "PRE":
                ext_p = _clean_num(meta.get("preMarketPrice"))
                ext_chg = _clean_num(meta.get("preMarketChange"))
                ext_pct = _clean_num(meta.get("preMarketChangePercent"))
                ext_ts = _clean_int(meta.get("preMarketTime"))
            else:
                ext_p = _clean_num(meta.get("postMarketPrice"))
                ext_chg = _clean_num(meta.get("postMarketChange"))
                ext_pct = _clean_num(meta.get("postMarketChangePercent"))
                ext_ts = _clean_int(meta.get("postMarketTime"))
            if ext_p and ext_p > 0:
                if ext_chg is None and regular_price:
                    ext_chg = round(ext_p - regular_price, 4)
                if ext_pct is None and ext_chg is not None and regular_price:
                    ext_pct = round(ext_chg / regular_price * 100.0, 4)
                ext_time = None
                if ext_ts:
                    utc_t = dt.datetime.fromtimestamp(ext_ts, tz=dt.timezone.utc)
                    off = -4 if _is_us_eastern_dst(utc_t) else -5
                    ext_time = (utc_t + dt.timedelta(hours=off)).strftime("%Y-%m-%d %H:%M:%S")
                return {
                    "session": us_state,
                    "price": round(ext_p, 4),
                    "change": _round_opt(ext_chg, 4),
                    "pct": _round_opt(ext_pct, 4),
                    "time": ext_time,
                    "source": "yahoo",
                }
        except Exception:
            pass

    # L2: Eastmoney trends2/get extended intraday
    if secid:
        try:
            url = (
                f"https://push2.eastmoney.com/api/qt/stock/trends2/get?secid={secid}"
                "&fields1=f1,f2,f3,f4,f5,f6,f7,f8&fields2=f51,f52,f53&iscr=1&ndays=1"
            )
            _, raw = _http_fetch(url, headers={"Referer": "https://quote.eastmoney.com/"}, timeout=min(timeout, 5.0), retries=0)
            d = json.loads(raw.decode("utf-8")).get("data") or {}
            trends = d.get("trends") or []
            if trends:
                parts = str(trends[-1]).split(",")
                ext_p = _clean_num(parts[2]) if len(parts) >= 3 else None
                ext_t = _clean_str(parts[0])
                if ext_p and ext_p > 0 and regular_price and abs(ext_p - regular_price) > 1e-6:
                    chg = round(ext_p - regular_price, 4)
                    pct = round(chg / regular_price * 100.0, 4)
                    return {
                        "session": us_state,
                        "price": round(ext_p, 4),
                        "change": chg,
                        "pct": pct,
                        "time": ext_t,
                        "source": "eastmoney",
                    }
        except Exception:
            pass
    return None


def _fetch_quotes_core(
    resolved_list: list[dict[str, Any]],
    settings: dict[str, Any],
    sessions: dict[str, Any],
    allow_cache: bool,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], str]:
    """Unified batch quote engine for fetch_all and fetch_quotes_only."""
    cfg = _get_data_cfg(settings)
    timeout = cfg["timeoutSec"]

    # 1. Batch-probe any US symbols missing eastmoneySecid
    unknown_us = [
        r["code"]
        for r in resolved_list
        if r.get("valid") and r["market"] == "US" and r["assetType"] != "INDEX" and not r.get("eastmoneySecid")
    ]
    if unknown_us:
        probed = _probe_us_secids_batch(list(dict.fromkeys(unknown_us)), timeout)
        dirty_reg = False
        for r in resolved_list:
            if r["market"] == "US" and r["code"] in probed:
                hit = probed[r["code"]]
                r["eastmoneySecid"] = hit["eastmoneySecid"]
                r["exchange"] = hit["exchange"]
                if hit.get("name") and not r.get("name"):
                    r["name"] = hit["name"]
                _registry_update(r["symbol"], hit)
                dirty_reg = True
        if dirty_reg:
            _save_registry()

    # 2. L1: Eastmoney batch ulist.np/get
    em_targets = [
        (r["symbol"], r.get("eastmoneySecid") or "", r["market"], r["assetType"])
        for r in resolved_list
        if r.get("valid")
    ]
    em_quotes, em_extras = _fetch_eastmoney_quotes_batch(em_targets, sessions, timeout, cfg["maxWorkers"])

    # 3. L2: Tencent batch for:
    #    - any symbol missing from Eastmoney
    #    - any HK symbol missing boardLot or ETF missing AUM
    #    - any US stock missing ADR check (fast single batch, <=40/call, ~0.12s)
    need_tencent: list[tuple[str, str, str, str]] = []
    for r in resolved_list:
        if not r.get("valid"):
            continue
        sym = r["symbol"]
        q = em_quotes.get(sym)
        if q is None:
            need_tencent.append((sym, r.get("tencentCode") or "", r["market"], r["assetType"]))
        elif r["market"] == "HK" and r["assetType"] != "INDEX" and r.get("boardLot") is None:
            need_tencent.append((sym, r.get("tencentCode") or "", r["market"], r["assetType"]))
        elif r["market"] == "HK" and r["assetType"] == "ETF" and q.get("totalCap") is None:
            need_tencent.append((sym, r.get("tencentCode") or "", r["market"], r["assetType"]))

    tq_data = _fetch_tencent_quotes_batch(need_tencent, timeout, sessions) if need_tencent else {}

    # Merge L1 + L2 and enrich registry metadata (HK boardLot, ETF detection, etc.)
    final_quotes: dict[str, dict[str, Any]] = {}
    meta_out: dict[str, dict[str, Any]] = {}
    reg_dirty = False
    used_sources: set[str] = set()

    for r in resolved_list:
        sym = r["symbol"]
        if not sym:
            continue
        em_q = em_quotes.get(sym)
        em_x = em_extras.get(sym) or {}
        tq_rec = tq_data.get(sym) or {}
        tq_q = tq_rec.get("quote")

        if em_q is not None:
            q = dict(em_q)
            used_sources.add("eastmoney")
            # Fill HK boardLot / HK ETF AUM / quoteTime from Tencent supplement if fetched
            if r["market"] == "HK" and r["assetType"] != "INDEX":
                lot = r.get("boardLot") or tq_rec.get("boardLot")
                if lot:
                    q["boardLot"] = lot
                    if r.get("boardLot") is None:
                        r["boardLot"] = lot
                        _registry_update(sym, {"boardLot": lot})
                        reg_dirty = True
            if q.get("totalCap") is None and tq_q and tq_q.get("totalCap"):
                q["totalCap"] = tq_q["totalCap"]
            if q.get("floatCap") is None and tq_q and tq_q.get("floatCap"):
                q["floatCap"] = tq_q["floatCap"]
            if tq_q and tq_q.get("quoteTime"):
                q["quoteTime"] = tq_q["quoteTime"]
            final_quotes[sym] = q
            meta_out[sym] = {
                "name": em_x.get("name") or tq_rec.get("name") or r.get("name"),
                "industry": em_x.get("industry"),
                "subType": tq_rec.get("subType"),
                "adrRatio": tq_rec.get("adrRatio"),
                "enName": tq_rec.get("enName"),
            }
        elif tq_q is not None:
            q = dict(tq_q)
            used_sources.add("tencent")
            if r["market"] == "HK" and q.get("boardLot") and r.get("boardLot") is None:
                r["boardLot"] = q["boardLot"]
                _registry_update(sym, {"boardLot": q["boardLot"]})
                reg_dirty = True
            final_quotes[sym] = q
            meta_out[sym] = {
                "name": tq_rec.get("name") or r.get("name"),
                "industry": None,
                "subType": tq_rec.get("subType"),
                "adrRatio": tq_rec.get("adrRatio"),
                "enName": tq_rec.get("enName"),
            }

    if reg_dirty:
        _save_registry()

    # 4. L3: Local snapshot fallback ONLY if allow_cache=True
    cached_snap = _read_json_file(QUOTES_SNAPSHOT_PATH) if allow_cache else None
    cached_quotes = (cached_snap.get("quotes") if isinstance(cached_snap, dict) else {}) or {}

    for r in resolved_list:
        sym = r["symbol"]
        if not sym or sym in final_quotes:
            continue
        if allow_cache and sym in cached_quotes and isinstance(cached_quotes[sym], dict):
            q = dict(cached_quotes[sym])
            q["isStale"] = True
            q["status"] = "degraded"
            q["source"] = f"cache:{q.get('source', 'unknown')}"
            final_quotes[sym] = q
            used_sources.add("cache")
        else:
            sess = sessions.get(r["market"] or "US") or {}
            final_quotes[sym] = _empty_quote(
                r.get("currency") or "USD",
                sess.get("state") or "CLOSED",
                r.get("boardLot"),
                status="error",
            )

    # 5. US Extended Hours (only during US PRE/POST)
    us_state = (sessions.get("US") or {}).get("state") or "CLOSED"
    if us_state in ("PRE", "POST"):
        us_ext_targets = [
            r for r in resolved_list
            if r.get("valid") and r["market"] == "US" and r["assetType"] != "INDEX"
            and (final_quotes.get(r["symbol"]) or {}).get("status") == "ok"
        ]
        if us_ext_targets:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(cfg["maxWorkers"], 4)) as ex:
                fut_map = {
                    ex.submit(
                        _fetch_us_extended_hours,
                        r["symbol"],
                        r.get("yahooSymbol") or "",
                        r.get("eastmoneySecid"),
                        final_quotes[r["symbol"]].get("price"),
                        us_state,
                        timeout,
                    ): r["symbol"]
                    for r in us_ext_targets
                }
                for fut in concurrent.futures.as_completed(fut_map):
                    sym = fut_map[fut]
                    try:
                        ext = fut.result()
                        if ext is not None:
                            final_quotes[sym]["extendedHours"] = ext
                    except Exception:
                        pass

    # Save fresh quotes snapshot for offline L3 resilience
    ok_quotes = {k: v for k, v in final_quotes.items() if v.get("status") == "ok"}
    if ok_quotes:
        prev_snap = _read_json_file(QUOTES_SNAPSHOT_PATH)
        merged_snap = dict((prev_snap or {}).get("quotes") or {})
        merged_snap.update(ok_quotes)
        _atomic_write_json(
            QUOTES_SNAPSHOT_PATH,
            {"updatedTs": time.time(), "quotes": merged_snap},
            compact=True,
        )

    src_summary = "+".join(sorted(used_sources)) if used_sources else "none"
    return final_quotes, meta_out, src_summary


# ==============================================================================
# Long-History Daily K-Lines (HFQ Storage + 4-Level Safe Anchor qfq_geometric)
# ==============================================================================


def _fetch_kline_eastmoney_raw(
    secid: str, market: str, fqt: int, years: int, timeout: float
) -> list[list[Any]]:
    """L1 Eastmoney push2his daily K-line. Returns compact [date, o, c, h, l, vol_shares, amt, turn]."""
    if not secid or _BREAKER.is_open("push2his.eastmoney.com"):
        return []
    today = dt.datetime.now(dt.timezone.utc).date()
    beg_year = max(1990, today.year - years - 1)
    beg = f"{beg_year}0101"
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}"
        f"&klt=101&fqt={fqt}&beg={beg}&end=20500101&lmt=10000"
        "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f59,f61"
    )
    _, raw = _http_fetch(
        url,
        headers={"Referer": "https://quote.eastmoney.com/"},
        timeout=min(timeout, 6.0),
        retries=0,
        domain_key="push2his.eastmoney.com",
    )
    klines = ((json.loads(raw.decode("utf-8")).get("data") or {}).get("klines")) or []
    bars: list[list[Any]] = []
    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        d = parts[0].strip()
        o = _clean_num(parts[1])
        c = _clean_num(parts[2])
        h = _clean_num(parts[3])
        l_p = _clean_num(parts[4])
        v = _clean_num(parts[5])
        amt = _clean_num(parts[6]) if len(parts) > 6 else None
        turn = _clean_num(parts[8]) if len(parts) > 8 else None
        if not d or o is None or c is None or h is None or l_p is None:
            continue
        if o <= 0 or c <= 0 or h <= 0 or l_p <= 0:
            continue
        vol_shares = int(round(v * 100)) if (v is not None and market == "CN") else (int(round(v)) if v is not None else None)
        if amt is not None and amt <= 0:
            amt = None
        bars.append([d, o, c, h, l_p, vol_shares, amt, turn])
    return bars


def _fetch_kline_tencent_raw(
    tencent_code: str, market: str, asset_type: str, years: int, timeout: float
) -> tuple[list[list[Any]], str]:
    """L2 Tencent paginated daily K-line (HFQ for CN/HK equities/ETFs, day for indices, QFQ for US)."""
    if not tencent_code:
        return [], "unadjusted"
    today = dt.datetime.now(dt.timezone.utc).date()
    start_year = max(1995, today.year - years)

    if asset_type == "INDEX":
        endpoint = "https://web.ifzq.gtimg.cn/appstock/app/kline/kline"
        fq_suffix = ""
        stored_mode = "unadjusted"
    elif market == "CN":
        endpoint = "https://web.ifzq.gtimg.cn/appstock/app/newfqkline/get"
        fq_suffix = ",hfq"
        stored_mode = "hfq"
    elif market == "HK":
        endpoint = "https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get"
        fq_suffix = ",hfq"
        stored_mode = "hfq"
    else:
        # US Tencent usfqkline supports single 640-bar window (no long range pagination)
        endpoint = "https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get"
        fq_suffix = ",qfq"
        stored_mode = "qfq_raw"

    # Build 2-year inclusive windows (~485 trading days < 640 Tencent cap, zero clipping!)
    windows: list[tuple[str, str]] = []
    if market == "US":
        windows.append(("", ""))
    else:
        cur_end_y = today.year
        while cur_end_y >= start_year:
            cur_start_y = max(start_year, cur_end_y - 1)
            windows.append((f"{cur_start_y}-01-01", f"{cur_end_y}-12-31"))
            cur_end_y = cur_start_y - 1
        windows.reverse()

    by_date: dict[str, list[Any]] = {}
    for w_start, w_end in windows:
        if w_start:
            param = f"{tencent_code},day,{w_start},{w_end},640{fq_suffix}"
        else:
            param = f"{tencent_code},day,,,640{fq_suffix}"
        url = f"{endpoint}?param={param}"
        try:
            _, raw = _http_fetch(url, headers={"Referer": "https://gu.qq.com/"}, timeout=timeout, retries=1)
            payload = json.loads(raw.decode("utf-8"))
            data = payload.get("data")
            if not isinstance(data, dict) or not data:
                continue
            key = next(iter(data.keys()))
            obj = data[key]
            if not isinstance(obj, dict):
                continue
            arr_key = next((k for k in ("hfqday", "qfqday", "day") if k in obj), None)
            if not arr_key:
                continue
            if arr_key == "day" and stored_mode == "hfq":
                stored_mode = "unadjusted"
            for row in obj.get(arr_key) or []:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                d = str(row[0]).strip()
                o = _clean_num(row[1])
                c = _clean_num(row[2])
                h = _clean_num(row[3])
                l_p = _clean_num(row[4])
                v = _clean_num(row[5])
                if not d or o is None or c is None or h is None or l_p is None:
                    continue
                if o <= 0 or c <= 0 or h <= 0 or l_p <= 0:
                    continue
                vol_shares = int(round(v * 100)) if (v is not None and market == "CN") else (int(round(v)) if v is not None else None)
                amt: float | None = None
                turn: float | None = None
                # HK Tencent bars often have [date,o,c,h,l,vol,{},turnover,amount_wan]
                if market == "HK" and len(row) >= 9:
                    turn = _clean_num(row[7])
                    amt_wan = _clean_num(row[8])
                    if amt_wan is not None and amt_wan > 0:
                        amt = round(amt_wan * 10000.0, 2)
                by_date[d] = [d, o, c, h, l_p, vol_shares, amt, turn]
        except Exception:
            continue

    bars = [by_date[d] for d in sorted(by_date.keys())]
    return bars, stored_mode


def _fetch_kline_yahoo_raw(
    yahoo_sym: str, market: str, asset_type: str, years: int, timeout: float
) -> tuple[list[list[Any]], str]:
    """L2/L3 Yahoo v8 daily K-line using adjclose/close geometric adjustment (qfq_geometric)."""
    if not yahoo_sym or _BREAKER.is_open("query1.finance.yahoo.com"):
        return [], "unadjusted"
    rng = "10y" if years > 5 else "5y"
    if years > 10:
        rng = "max"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(yahoo_sym)}?range={rng}&interval=1d"
    _, raw = _http_fetch(
        url,
        headers={"Referer": "https://finance.yahoo.com/"},
        timeout=timeout,
        retries=0,
        domain_key="query1.finance.yahoo.com",
    )
    res = ((json.loads(raw.decode("utf-8")).get("chart") or {}).get("result") or [None])[0]
    if not isinstance(res, dict):
        return [], "unadjusted"
    timestamps = res.get("timestamp") or []
    ind = res.get("indicators") or {}
    q = (ind.get("quote") or [{}])[0]
    opens = q.get("open") or []
    closes = q.get("close") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    vols = q.get("volume") or []
    adj_closes = ((ind.get("adjclose") or [{}])[0]).get("adjclose") or []

    by_date: dict[str, list[Any]] = {}
    is_idx = asset_type == "INDEX"
    for i, ts in enumerate(timestamps):
        if ts is None or i >= len(closes):
            continue
        o = _clean_num(opens[i] if i < len(opens) else None)
        c = _clean_num(closes[i])
        h = _clean_num(highs[i] if i < len(highs) else None)
        l_p = _clean_num(lows[i] if i < len(lows) else None)
        v = _clean_int(vols[i] if i < len(vols) else None)
        adj_c = _clean_num(adj_closes[i] if i < len(adj_closes) else None)
        if c is None or c <= 0:
            continue
        if o is None or o <= 0:
            o = c
        if h is None or h <= 0:
            h = max(o, c)
        if l_p is None or l_p <= 0:
            l_p = min(o, c)

        # Convert timestamp to local exchange trading date
        utc_t = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
        if market in ("CN", "HK"):
            local_d = (utc_t + dt.timedelta(hours=8)).date().isoformat()
        else:
            off = -4 if _is_us_eastern_dst(utc_t) else -5
            local_d = (utc_t + dt.timedelta(hours=off)).date().isoformat()

        if not is_idx and adj_c is not None and adj_c > 0:
            ratio = adj_c / c
            o_adj = round(o * ratio, 4)
            c_adj = round(adj_c, 4)
            h_adj = round(max(h * ratio, o_adj, c_adj), 4)
            l_adj = round(min(l_p * ratio, o_adj, c_adj), 4)
            if l_adj <= 0:
                continue
            by_date[local_d] = [local_d, o_adj, c_adj, h_adj, l_adj, v, None, None]
        else:
            by_date[local_d] = [local_d, round(o, 4), round(c, 4), round(h, 4), round(l_p, 4), v, None, None]

    bars = [by_date[d] for d in sorted(by_date.keys())]
    mode = "unadjusted" if is_idx else "qfq_geometric"
    return bars, mode


def _fetch_unadjusted_anchor_bars(resolved: dict[str, Any], timeout: float) -> dict[str, float]:
    """Level-2 anchor helper: fetch latest ~10 unadjusted daily closes by date."""
    out: dict[str, float] = {}
    market = resolved["market"]
    secid = resolved.get("eastmoneySecid")
    tcode = resolved.get("tencentCode")

    # Try Eastmoney fqt=0 if breaker closed
    if secid and not _BREAKER.is_open("push2his.eastmoney.com"):
        try:
            url = (
                f"https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}"
                "&klt=101&fqt=0&beg=20200101&end=20500101&lmt=10"
                "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56"
            )
            _, raw = _http_fetch(
                url, headers={"Referer": "https://quote.eastmoney.com/"}, timeout=min(timeout, 4.0), retries=0,
                domain_key="push2his.eastmoney.com",
            )
            for line in ((json.loads(raw.decode("utf-8")).get("data") or {}).get("klines")) or []:
                parts = str(line).split(",")
                if len(parts) >= 3:
                    c = _clean_num(parts[2])
                    if c and c > 0:
                        out[parts[0]] = c
            if out:
                return out
        except Exception:
            pass

    # Fallback: Tencent unadjusted kline/kline (last 10 bars)
    if tcode:
        try:
            url = f"https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param={tcode},day,,,10"
            _, raw = _http_fetch(url, headers={"Referer": "https://gu.qq.com/"}, timeout=min(timeout, 5.0), retries=0)
            data = (json.loads(raw.decode("utf-8")).get("data")) or {}
            if isinstance(data, dict) and data:
                k = next(iter(data.keys()))
                for row in (data[k] or {}).get("day") or []:
                    if isinstance(row, list) and len(row) >= 3:
                        c = _clean_num(row[2])
                        if c and c > 0:
                            out[str(row[0])] = c
        except Exception:
            pass
    return out


def _apply_4level_qfq_geometric(
    raw_bars: list[list[Any]],
    stored_mode: str,
    resolved: dict[str, Any],
    anchor_quote: dict[str, Any] | None,
    timeout: float,
) -> tuple[list[dict[str, Any]], str, str | None]:
    """
    Convert compact raw bars into in-memory KlineBar dicts.
    For stored_mode == 'hfq', applies 4-level safe anchor scaling -> qfq_geometric (guaranteed min(low) > 0).
    """
    if not raw_bars:
        return [], "unadjusted" if resolved["assetType"] == "INDEX" else "qfq_geometric", "empty_kline"

    is_idx = resolved["assetType"] == "INDEX"
    quality_warning: str | None = None
    scale = 1.0
    final_method = stored_mode

    if is_idx:
        final_method = "unadjusted"
        scale = 1.0
    elif stored_mode == "qfq_geometric":
        final_method = "qfq_geometric"
        scale = 1.0
    elif stored_mode == "hfq":
        last_date = raw_bars[-1][0]
        last_hfq_close = float(raw_bars[-1][2])
        anchored = False

        # Level 1: Date-aligned anchor_quote (same-day price or next-day prevClose)
        if isinstance(anchor_quote, dict) and anchor_quote.get("status") in ("ok", "degraded"):
            q_price = _clean_num(anchor_quote.get("price"))
            q_prev = _clean_num(anchor_quote.get("prevClose"))
            q_time = _clean_str(anchor_quote.get("quoteTime")) or ""
            q_date = q_time[:10] if len(q_time) >= 10 else ""
            if q_date == last_date and q_price and q_price > 0 and last_hfq_close > 0:
                scale = q_price / last_hfq_close
                anchored = True
                final_method = "qfq_geometric"
            elif q_date > last_date and q_prev and q_prev > 0 and last_hfq_close > 0:
                scale = q_prev / last_hfq_close
                anchored = True
                final_method = "qfq_geometric"

        # Level 2: Exact matching date from unadjusted bars (handles standalone / suspended / new-day edge)
        if not anchored:
            unadj_map = _fetch_unadjusted_anchor_bars(resolved, timeout)
            for row in reversed(raw_bars[-15:]):
                d_str = row[0]
                hfq_c = float(row[2])
                if d_str in unadj_map and hfq_c > 0:
                    scale = unadj_map[d_str] / hfq_c
                    anchored = True
                    final_method = "qfq_geometric"
                    break

        # Level 3: Fallback to anchor_quote price/prevClose even without date match
        if not anchored and isinstance(anchor_quote, dict):
            q_ref = _clean_num(anchor_quote.get("price")) or _clean_num(anchor_quote.get("prevClose"))
            if q_ref and q_ref > 0 and last_hfq_close > 0:
                scale = q_ref / last_hfq_close
                anchored = True
                final_method = "qfq_geometric"
                quality_warning = "anchor_fallback_quote"

        # Level 4: Unanchored HFQ fallback (honest adjustMethod="hfq")
        if not anchored:
            scale = 1.0
            final_method = "hfq"
            quality_warning = "unanchored_hfq_no_quote"
    elif stored_mode == "qfq_raw":
        min_l = min(float(r[4]) for r in raw_bars)
        if min_l <= 0:
            quality_warning = "negative_qfq_raw_filtered"
        final_method = "qfq_raw"
        scale = 1.0
    else:
        final_method = "unadjusted"
        scale = 1.0

    # Materialize KlineBar dicts with strict positivity and OHLC sanity
    out_bars: list[dict[str, Any]] = []
    for row in raw_bars:
        d_str = str(row[0])
        o = round(float(row[1]) * scale, 4)
        c = round(float(row[2]) * scale, 4)
        h = round(float(row[3]) * scale, 4)
        l_p = round(float(row[4]) * scale, 4)
        if o <= 0 or c <= 0 or h <= 0 or l_p <= 0:
            continue
        if h < max(o, c):
            h = max(o, c)
        if l_p > min(o, c):
            l_p = min(o, c)
        vol = _clean_int(row[5]) if len(row) > 5 else None
        amt = _round_opt(_clean_num(row[6]), 2) if len(row) > 6 else None
        turn = _round_opt(_clean_num(row[7]), 4) if len(row) > 7 else None
        out_bars.append({
            "date": d_str,
            "open": o,
            "close": c,
            "high": h,
            "low": l_p,
            "volume": vol,
            "amount": amt,
            "turnover": turn,
        })

    return out_bars, final_method, quality_warning


def fetch_kline_single(
    symbol: str,
    settings: dict,
    years: int = 10,
    allow_cache: bool = True,
    anchor_quote: dict | None = None,
) -> dict:
    """Fetch 5~10y daily K-line for a single canonical/alias symbol with qfq_geometric scaling."""
    _ensure_cache_dirs()
    cfg = _get_data_cfg(settings)
    sessions = compute_market_sessions()
    resolved = resolve_symbol(symbol, settings, allow_network=True)
    canon = resolved.get("symbol") or str(symbol)

    if not resolved.get("valid"):
        return {
            "symbol": canon,
            "klineMeta": {
                "source": "none",
                "adjustMethod": "unadjusted",
                "count": 0,
                "startDate": None,
                "endDate": None,
                "lastBarComplete": False,
                "isShortHistory": True,
                "qualityWarning": "invalid_symbol",
                "status": "error",
                "isStale": False,
            },
            "bars": [],
        }

    market = resolved["market"]
    asset_type = resolved["assetType"]
    cache_path = KLINE_CACHE_DIR / f"{_safe_cache_stem(canon)}.json"

    # TTL: 2h while market is open, 10h when closed
    m_state = (sessions.get(market) or {}).get("state") or "CLOSED"
    ttl_sec = 2 * 3600 if m_state in ("OPEN", "LUNCH") else 10 * 3600

    raw_bars: list[list[Any]] = []
    stored_mode = "unadjusted" if asset_type == "INDEX" else "hfq"
    source_used = "none"
    is_stale = False

    # Check sharded disk cache
    cached_obj = _read_json_file(cache_path)
    if allow_cache and isinstance(cached_obj, dict) and cached_obj.get("bars"):
        c_years = int(cached_obj.get("years") or 0)
        if _is_fresh(cache_path, ttl_sec) and c_years >= years:
            raw_bars = cached_obj["bars"]
            stored_mode = cached_obj.get("storedMode") or stored_mode
            source_used = cached_obj.get("source") or "cache"

    # Live fetch with ordered L1 -> L2 -> L3
    if not raw_bars:
        timeout = cfg["timeoutSec"]
        # L1: Eastmoney push2his (fqt=2 for stocks/ETFs, fqt=0 for indices)
        if resolved.get("eastmoneySecid"):
            try:
                fqt = 0 if asset_type == "INDEX" else 2
                em_bars = _fetch_kline_eastmoney_raw(
                    resolved["eastmoneySecid"], market, fqt, years, timeout
                )
                if em_bars:
                    raw_bars = em_bars
                    stored_mode = "unadjusted" if asset_type == "INDEX" else "hfq"
                    source_used = "eastmoney"
            except Exception:
                pass

        # L2: Market-optimal reliable backup
        if not raw_bars:
            if market == "US":
                # US primary backup: Yahoo v8 (full 10y adjclose/close qfq_geometric in 1 call!)
                if resolved.get("yahooSymbol"):
                    try:
                        y_bars, y_mode = _fetch_kline_yahoo_raw(
                            resolved["yahooSymbol"], market, asset_type, years, timeout
                        )
                        if y_bars:
                            raw_bars = y_bars
                            stored_mode = y_mode
                            source_used = "yahoo"
                    except Exception:
                        pass
                # US L3: Tencent usfqkline
                if not raw_bars and resolved.get("tencentCode") and asset_type != "INDEX":
                    try:
                        t_bars, t_mode = _fetch_kline_tencent_raw(
                            resolved["tencentCode"], market, asset_type, years, timeout
                        )
                        if t_bars:
                            raw_bars = t_bars
                            stored_mode = t_mode
                            source_used = "tencent"
                    except Exception:
                        pass
            else:
                # CN & HK primary backup: Tencent paginated HFQ (10y exact latest bar, zero 429!)
                if resolved.get("tencentCode"):
                    try:
                        t_bars, t_mode = _fetch_kline_tencent_raw(
                            resolved["tencentCode"], market, asset_type, years, timeout
                        )
                        if t_bars:
                            raw_bars = t_bars
                            stored_mode = t_mode
                            source_used = "tencent"
                    except Exception:
                        pass
                # CN & HK L3: Yahoo v8
                if not raw_bars and resolved.get("yahooSymbol"):
                    try:
                        y_bars, y_mode = _fetch_kline_yahoo_raw(
                            resolved["yahooSymbol"], market, asset_type, years, timeout
                        )
                        if y_bars:
                            raw_bars = y_bars
                            stored_mode = y_mode
                            source_used = "yahoo"
                    except Exception:
                        pass

        # Persist fresh raw bars shard
        if raw_bars:
            _atomic_write_json(
                cache_path,
                {
                    "symbol": canon,
                    "source": source_used,
                    "storedMode": stored_mode,
                    "years": years,
                    "updatedTs": time.time(),
                    "bars": raw_bars,
                },
                compact=True,
            )
        elif allow_cache and isinstance(cached_obj, dict) and cached_obj.get("bars"):
            raw_bars = cached_obj["bars"]
            stored_mode = cached_obj.get("storedMode") or stored_mode
            source_used = f"cache:{cached_obj.get('source', 'unknown')}"
            is_stale = True

    # Trim window to requested years (keep slight buffer for MA250 warmup -> +1 year if available)
    if raw_bars and years > 0:
        cutoff_y = dt.datetime.now(dt.timezone.utc).date().year - years - 1
        cutoff_str = f"{cutoff_y}-01-01"
        trimmed = [b for b in raw_bars if b[0] >= cutoff_str]
        if len(trimmed) >= 60:
            raw_bars = trimmed

    bars, adjust_method, quality_warn = _apply_4level_qfq_geometric(
        raw_bars, stored_mode, resolved, anchor_quote, cfg["timeoutSec"]
    )

    if bars:
        start_d = bars[0]["date"]
        end_d = bars[-1]["date"]
        last_complete = _compute_last_bar_complete(end_d, market, sessions)
        is_short = len(bars) < 250
        status = "degraded" if (is_stale or quality_warn is not None) else "ok"
    else:
        start_d = None
        end_d = None
        last_complete = False
        is_short = True
        status = "error"

    return {
        "symbol": canon,
        "klineMeta": {
            "source": source_used,
            "adjustMethod": adjust_method,
            "count": len(bars),
            "startDate": start_d,
            "endDate": end_d,
            "lastBarComplete": last_complete,
            "isShortHistory": is_short,
            "qualityWarning": quality_warn,
            "status": status,
            "isStale": is_stale,
        },
        "bars": bars,
    }


# ==============================================================================
# Multi-Period Fundamentals (CN / HK / US + SEC EDGAR XBRL <50KB Backup)
# ==============================================================================


def _empty_period(report_date: str, report_currency: str, accounting_std: str) -> dict[str, Any]:
    return {
        "reportDate": report_date,
        "noticeDate": None,
        "startDate": None,
        "fiscalYear": int(report_date[:4]) if len(report_date) >= 4 and report_date[:4].isdigit() else None,
        "periodType": "OTHER",
        "isCumulative": True,
        "reportTypeName": None,
        "reportCurrency": report_currency,
        "accountingStandard": accounting_std,
        "revenue": None,
        "grossProfit": None,
        "operatingProfit": None,
        "netProfit": None,
        "deductedNetProfit": None,
        "epsBasic": None,
        "epsDiluted": None,
        "bps": None,
        "dps": None,
        "totalAssets": None,
        "totalLiabilities": None,
        "totalEquity": None,
        "parentEquity": None,
        "currentAssets": None,
        "currentLiabilities": None,
        "cashAndEquivalents": None,
        "shortTermDebt": None,
        "longTermDebt": None,
        "totalDebt": None,
        "sharesOutstanding": None,
        "operatingCashFlow": None,
        "investingCashFlow": None,
        "financingCashFlow": None,
        "capex": None,
        "freeCashFlow": None,
        "grossMarginPct": None,
        "netMarginPct": None,
        "roePct": None,
        "roaPct": None,
        "roicPct": None,
        "debtToAssetPct": None,
        "currentRatio": None,
        "quickRatio": None,
        "revenueYoyPct": None,
        "netProfitYoyPct": None,
        "epsYoyPct": None,
        "dividendYieldPct": None,
        "dividendPayoutPct": None,
        "dividendDesc": None,
    }


def _norm_date(val: Any) -> str | None:
    s = _clean_str(val)
    if not s:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else None


def _norm_currency(val: Any, default: str = "USD") -> str:
    s = (_clean_str(val) or "").upper()
    if not s:
        return default
    if s in ("CNY", "RMB", "人民币", "人民币元"):
        return "CNY"
    if s in ("HKD", "港元", "港币"):
        return "HKD"
    if s in ("USD", "美元", "US$"):
        return "USD"
    if s in ("EUR", "欧元"):
        return "EUR"
    if s in ("GBP", "英镑"):
        return "GBP"
    if s in ("JPY", "日元"):
        return "JPY"
    return s[:3] if len(s) >= 3 and s[:3].isalpha() else default


def _norm_accounting_std(val: Any, market: str) -> str:
    s = (_clean_str(val) or "").upper()
    if "美国" in s or "US" in s or "GAAP" in s:
        return "US_GAAP"
    if "国际" in s or "IFRS" in s:
        return "IFRS"
    if "香港" in s or "HKFRS" in s:
        return "HKFRS"
    if "中国" in s or "CAS" in s or market == "CN":
        return "CAS"
    if market == "HK":
        return "IFRS"
    if market == "US":
        return "US_GAAP"
    return "OTHER"


def _em_datacenter_get(
    report_name: str, flt: str, sort_col: str, page_size: int, timeout: float
) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode({
        "reportName": report_name,
        "columns": "ALL",
        "filter": flt,
        "sortColumns": sort_col,
        "sortTypes": "-1",
        "pageNumber": 1,
        "pageSize": page_size,
        "source": "WEB",
        "client": "WEB",
    })
    url = f"https://datacenter-web.eastmoney.com/api/data/v1/get?{qs}"
    _, raw = _http_fetch(
        url, headers={"Referer": "https://emweb.securities.eastmoney.com/"}, timeout=timeout, retries=1
    )
    d = json.loads(raw.decode("utf-8"))
    return ((d.get("result") or {}).get("data")) or []


def _fetch_cn_fundamentals(
    resolved: dict[str, Any], timeout: float
) -> tuple[dict[str, Any], str | None]:
    """CN fundamentals: fuse RPT_F10_FINANCE_MAINFINADATA + RPT_LICO_FN_CPD + GCASHFLOW."""
    code = resolved["code"]
    ex = resolved["symbol"].split(":")[0]
    secucode = f"{code}.{ex}"
    org_type_hint: str | None = None

    main_rows: list[dict[str, Any]] = []
    cpd_rows: list[dict[str, Any]] = []
    cf_rows: list[dict[str, Any]] = []

    try:
        main_rows = _em_datacenter_get("RPT_F10_FINANCE_MAINFINADATA", f'(SECUCODE="{secucode}")', "REPORT_DATE", 20, timeout)
    except Exception:
        pass
    try:
        cpd_rows = _em_datacenter_get("RPT_LICO_FN_CPD", f'(SECURITY_CODE="{code}")', "REPORTDATE", 20, timeout)
    except Exception:
        pass
    try:
        cf_rows = _em_datacenter_get("RPT_F10_FINANCE_GCASHFLOW", f'(SECUCODE="{secucode}")', "REPORT_DATE", 20, timeout)
    except Exception:
        pass

    cpd_by_date = {_norm_date(r.get("REPORTDATE")): r for r in cpd_rows if _norm_date(r.get("REPORTDATE"))}
    cf_by_date = {_norm_date(r.get("REPORT_DATE")): r for r in cf_rows if _norm_date(r.get("REPORT_DATE"))}

    periods_by_date: dict[str, dict[str, Any]] = {}
    for row in main_rows:
        rd = _norm_date(row.get("REPORT_DATE"))
        if not rd:
            continue
        if org_type_hint is None:
            org_type_hint = _clean_str(row.get("ORG_TYPE"))
        curr = _norm_currency(row.get("CURRENCY"), "CNY")
        p = _empty_period(rd, curr, "CAS")
        p["noticeDate"] = _norm_date(row.get("NOTICE_DATE"))
        p["startDate"] = f"{rd[:4]}-01-01"
        rtype = _clean_str(row.get("REPORT_TYPE")) or ""
        p["reportTypeName"] = _clean_str(row.get("REPORT_DATE_NAME")) or rtype
        if "年报" in rtype or rd.endswith("-12-31"):
            p["periodType"] = "FY"
        elif "三季" in rtype or rd.endswith("-09-30"):
            p["periodType"] = "Q3"
        elif "中报" in rtype or "半年" in rtype or rd.endswith("-06-30"):
            p["periodType"] = "H1"
        elif "一季" in rtype or rd.endswith("-03-31"):
            p["periodType"] = "Q1"
        p["isCumulative"] = True

        p["revenue"] = _clean_num(row.get("TOTALOPERATEREVE")) or _clean_num(row.get("OPERATE_INCOME_PK"))
        p["grossProfit"] = _clean_num(row.get("MLR"))
        p["operatingProfit"] = _clean_num(row.get("OPERATE_PROFIT_PK"))
        p["netProfit"] = _clean_num(row.get("PARENTNETPROFIT"))
        p["deductedNetProfit"] = _clean_num(row.get("KCFJCXSYJLR"))
        p["epsBasic"] = _clean_num(row.get("EPSJB"))
        p["epsDiluted"] = _clean_num(row.get("EPSXS"))
        p["bps"] = _clean_num(row.get("BPS"))
        p["totalAssets"] = _clean_num(row.get("TOTAL_ASSETS_PK"))
        p["totalLiabilities"] = _clean_num(row.get("LIABILITY"))
        p["totalEquity"] = _clean_num(row.get("TOTAL_EQUITY_PK"))
        p["parentEquity"] = _clean_num(row.get("TOTAL_EQUITY_PK"))
        p["sharesOutstanding"] = _clean_num(row.get("TOTAL_SHARE"))
        p["operatingCashFlow"] = _clean_num(row.get("NETCASH_OPERATE_PK"))
        p["investingCashFlow"] = _clean_num(row.get("NETCASH_INVEST_PK"))
        p["financingCashFlow"] = _clean_num(row.get("NETCASH_FINANCE_PK"))
        p["grossMarginPct"] = _round_opt(_clean_num(row.get("XSMLL")), 4)
        p["netMarginPct"] = _round_opt(_clean_num(row.get("XSJLL")), 4)
        p["roePct"] = _round_opt(_clean_num(row.get("ROEJQ")), 4)
        p["roaPct"] = _round_opt(_clean_num(row.get("ZZCJLL")), 4)
        p["roicPct"] = _round_opt(_clean_num(row.get("ROIC")), 4)
        p["debtToAssetPct"] = _round_opt(_clean_num(row.get("ZCFZL")), 4)
        p["currentRatio"] = _round_opt(_clean_num(row.get("LD")), 4)
        p["quickRatio"] = _round_opt(_clean_num(row.get("SD")), 4)
        p["revenueYoyPct"] = _round_opt(_clean_num(row.get("TOTALOPERATEREVETZ")), 4)
        p["netProfitYoyPct"] = _round_opt(_clean_num(row.get("PARENTNETPROFITTZ")), 4)
        p["epsYoyPct"] = _round_opt(_clean_num(row.get("EPSJBTZ")), 4)

        # Fuse CPD (dividend, noticeDate fallback)
        cpd = cpd_by_date.get(rd)
        if cpd:
            if p["noticeDate"] is None:
                p["noticeDate"] = _norm_date(cpd.get("NOTICE_DATE"))
            p["dividendDesc"] = _clean_str(cpd.get("ASSIGNDSCRPT"))
            zxgxl = _clean_num(cpd.get("ZXGXL"))
            if zxgxl is not None:
                p["dividendYieldPct"] = _round_opt(zxgxl * 100.0 if zxgxl < 0.5 else zxgxl, 4)

        # Fuse Cashflow (capex, cashAndEquivalents -> FCF)
        cf = cf_by_date.get(rd)
        if cf:
            capex = _clean_num(cf.get("CONSTRUCT_LONG_ASSET"))
            if capex is not None:
                p["capex"] = abs(capex)
            ocf = p["operatingCashFlow"] if p["operatingCashFlow"] is not None else _clean_num(cf.get("NETCASH_OPERATE"))
            p["operatingCashFlow"] = ocf
            if ocf is not None and p["capex"] is not None:
                p["freeCashFlow"] = round(ocf - p["capex"], 2)
            p["cashAndEquivalents"] = _clean_num(cf.get("END_CCE"))

        periods_by_date[rd] = p

    # Include any CPD-only latest period not yet in MAINFINADATA
    for rd, cpd in cpd_by_date.items():
        if rd not in periods_by_date:
            p = _empty_period(rd, "CNY", "CAS")
            p["noticeDate"] = _norm_date(cpd.get("NOTICE_DATE"))
            p["startDate"] = f"{rd[:4]}-01-01"
            dt_str = _clean_str(cpd.get("DATEMMDD")) or ""
            p["reportTypeName"] = _clean_str(cpd.get("DATATYPE")) or dt_str
            p["periodType"] = (
                "FY" if rd.endswith("-12-31") else ("Q3" if rd.endswith("-09-30") else ("H1" if rd.endswith("-06-30") else "Q1"))
            )
            p["revenue"] = _clean_num(cpd.get("TOTAL_OPERATE_INCOME"))
            p["netProfit"] = _clean_num(cpd.get("PARENT_NETPROFIT"))
            p["epsBasic"] = _clean_num(cpd.get("BASIC_EPS"))
            p["bps"] = _clean_num(cpd.get("BPS"))
            p["roePct"] = _round_opt(_clean_num(cpd.get("WEIGHTAVG_ROE")), 4)
            p["grossMarginPct"] = _round_opt(_clean_num(cpd.get("XSMLL")), 4)
            p["revenueYoyPct"] = _round_opt(_clean_num(cpd.get("YSTZ")), 4)
            p["netProfitYoyPct"] = _round_opt(_clean_num(cpd.get("SJLTZ")), 4)
            p["dividendDesc"] = _clean_str(cpd.get("ASSIGNDSCRPT"))
            periods_by_date[rd] = p

    history = [periods_by_date[d] for d in sorted(periods_by_date.keys(), reverse=True)][:20]
    if not history:
        return ({
            "status": "unavailable",
            "source": "eastmoney_cn_f10",
            "reason": "no_cn_f10_records",
            "accountingStandard": "CAS",
            "reportCurrency": "CNY",
            "currencyMismatchWithQuote": False,
            "latest": None,
            "history": [],
        }, org_type_hint)

    rep_curr = history[0]["reportCurrency"]
    return ({
        "status": "ok",
        "source": "eastmoney_cn_f10",
        "reason": None,
        "accountingStandard": "CAS",
        "reportCurrency": rep_curr,
        "currencyMismatchWithQuote": rep_curr != "CNY",
        "latest": history[0],
        "history": history,
    }, org_type_hint)


def _infer_hk_true_report_currency(
    latest_row: dict[str, Any], quote: dict[str, Any] | None, fx_rates: dict[str, Any] | None
) -> str:
    """
    Detect true reporting currency on Eastmoney RPT_HKF10_FN_MAININDICATOR.
    Eastmoney labels HK-listed Chinese firms with CURRENCY='HKD' (quote currency) while
    OPERATE_INCOME / BPS / EPS remain in CNY, whereas PB_TTM & PE_TTM use FX-adjusted ratios.
    Zero-request mathematical verification: implied_fx = quote.price / (BPS * PB_TTM).
    """
    declared = _norm_currency(latest_row.get("CURRENCY"), "HKD")
    if declared != "HKD":
        return declared

    q_price = _clean_num((quote or {}).get("price"))
    cny_to_hkd = 1.10
    if isinstance(fx_rates, dict):
        m = fx_rates.get("matrix") or {}
        rate = _clean_num((m.get("CNY") or {}).get("HKD"))
        if rate and rate > 0:
            cny_to_hkd = rate

    ratios: list[float] = []
    if q_price and q_price > 0:
        bps = _clean_num(latest_row.get("BPS"))
        pb_ttm = _clean_num(latest_row.get("PB_TTM"))
        if bps and bps > 0 and pb_ttm and pb_ttm > 0:
            ratios.append(q_price / (bps * pb_ttm))
        eps_ttm = _clean_num(latest_row.get("EPS_TTM"))
        pe_ttm = _clean_num(latest_row.get("PE_TTM"))
        if eps_ttm and eps_ttm > 0 and pe_ttm and pe_ttm > 0:
            ratios.append(q_price / (eps_ttm * pe_ttm))

    if ratios:
        implied = sum(ratios) / len(ratios)
        # If implied FX matches CNY->HKD closely and diverges significantly from 1.0 -> CNY!
        if abs(cny_to_hkd - 1.0) >= 0.04:
            if abs(implied - cny_to_hkd) < abs(implied - 1.0) and abs(implied - cny_to_hkd) / cny_to_hkd < 0.08:
                return "CNY"
    return declared


def _fetch_hk_fundamentals(
    resolved: dict[str, Any],
    quote: dict[str, Any] | None,
    fx_rates: dict[str, Any] | None,
    timeout: float,
) -> tuple[dict[str, Any], str | None]:
    """HK fundamentals: Eastmoney RPT_HKF10_FN_MAININDICATOR."""
    code5 = resolved["code"]
    org_type_hint: str | None = None
    try:
        rows = _em_datacenter_get(
            "RPT_HKF10_FN_MAININDICATOR", f'(SECUCODE="{code5}.HK")', "REPORT_DATE", 20, timeout
        )
    except Exception:
        rows = []

    if not rows:
        return ({
            "status": "unavailable",
            "source": "eastmoney_hk_f10",
            "reason": "no_hk_f10_records",
            "accountingStandard": "IFRS",
            "reportCurrency": None,
            "currencyMismatchWithQuote": False,
            "latest": None,
            "history": [],
        }, None)

    true_curr = _infer_hk_true_report_currency(rows[0], quote, fx_rates)
    org_type_hint = _clean_str(rows[0].get("ORG_TYPE"))

    history: list[dict[str, Any]] = []
    seen_dates: set[str] = set()
    for row in rows:
        rd = _norm_date(row.get("REPORT_DATE"))
        if not rd or rd in seen_dates:
            continue
        seen_dates.add(rd)
        p = _empty_period(rd, true_curr, "IFRS")
        p["startDate"] = _norm_date(row.get("START_DATE"))
        p["noticeDate"] = _norm_date(row.get("NOTICE_DATE"))
        p["reportTypeName"] = _clean_str(row.get("REPORT_TYPE"))
        dtc = _clean_str(row.get("DATE_TYPE_CODE")) or ""
        rtype = p["reportTypeName"] or ""
        if dtc == "001" or "年报" in rtype:
            p["periodType"] = "FY"
        elif dtc == "002" or "中报" in rtype:
            p["periodType"] = "H1"
        elif dtc == "003" or "一季" in rtype:
            p["periodType"] = "Q1"
        elif dtc == "004" or "三季" in rtype:
            p["periodType"] = "Q3"
        else:
            p["periodType"] = "OTHER"
        p["isCumulative"] = True

        p["revenue"] = _clean_num(row.get("OPERATE_INCOME"))
        p["grossProfit"] = _clean_num(row.get("GROSS_PROFIT"))
        p["operatingProfit"] = _clean_num(row.get("OPERATE_PROFIT"))
        p["netProfit"] = _clean_num(row.get("HOLDER_PROFIT"))
        p["epsBasic"] = _clean_num(row.get("BASIC_EPS"))
        p["epsDiluted"] = _clean_num(row.get("DILUTED_EPS"))
        p["bps"] = _clean_num(row.get("BPS"))
        p["dps"] = _clean_num(row.get("DPS_HKD"))
        p["totalAssets"] = _clean_num(row.get("TOTAL_ASSETS"))
        p["totalLiabilities"] = _clean_num(row.get("TOTAL_LIABILITIES"))
        p["totalEquity"] = _clean_num(row.get("TOTAL_PARENT_EQUITY"))
        p["parentEquity"] = _clean_num(row.get("TOTAL_PARENT_EQUITY"))
        p["cashAndEquivalents"] = _clean_num(row.get("END_CASH"))
        p["sharesOutstanding"] = _clean_num(row.get("ISSUED_COMMON_SHARES"))
        p["operatingCashFlow"] = _clean_num(row.get("NETCASH_OPERATE"))
        p["investingCashFlow"] = _clean_num(row.get("NETCASH_INVEST"))
        p["financingCashFlow"] = _clean_num(row.get("NETCASH_FINANCE"))
        p["grossMarginPct"] = _round_opt(_clean_num(row.get("GROSS_PROFIT_RATIO")), 4)
        p["netMarginPct"] = _round_opt(_clean_num(row.get("NET_PROFIT_RATIO")), 4)
        p["roePct"] = _round_opt(_clean_num(row.get("ROE_AVG")), 4)
        p["roaPct"] = _round_opt(_clean_num(row.get("ROA")), 4)
        p["roicPct"] = _round_opt(_clean_num(row.get("ROIC_YEARLY")), 4)
        p["debtToAssetPct"] = _round_opt(_clean_num(row.get("DEBT_ASSET_RATIO")), 4)
        p["currentRatio"] = _round_opt(_clean_num(row.get("CURRENT_RATIO")), 4)
        p["revenueYoyPct"] = _round_opt(_clean_num(row.get("OPERATE_INCOME_YOY")), 4)
        p["netProfitYoyPct"] = _round_opt(_clean_num(row.get("HOLDER_PROFIT_YOY")), 4)
        p["dividendYieldPct"] = _round_opt(_clean_num(row.get("DIVIDEND_RATE")), 4)
        div_ratio = _clean_num(row.get("DIVI_RATIO"))
        if div_ratio is not None:
            p["dividendPayoutPct"] = _round_opt(div_ratio * 100.0 if div_ratio <= 2.0 else div_ratio, 4)

        history.append(p)

    return ({
        "status": "ok",
        "source": "eastmoney_hk_f10",
        "reason": None,
        "accountingStandard": "IFRS",
        "reportCurrency": true_curr,
        "currencyMismatchWithQuote": true_curr != "HKD",
        "latest": history[0] if history else None,
        "history": history[:20],
    }, org_type_hint)


def _fetch_and_trim_sec_companyfacts(
    symbol: str,
    cik10: str,
    settings: dict[str, Any],
    allow_cache: bool,
    prefer_currency: str | None = None,
) -> dict[str, Any] | None:
    """
    Fetch SEC EDGAR companyfacts (gzip), trim in-memory to ~25 core XBRL tags,
    enforce <50KB disk cache (TTL 30 days) in cache/sec_facts/{safe_symbol}.json.
    """
    if _sec_config_required(settings):
        return None
    cache_path = SEC_FACTS_CACHE_DIR / f"{_safe_cache_stem(symbol)}.json"
    if allow_cache and _is_fresh(cache_path, 30 * 86400):
        cached = _read_json_file(cache_path)
        if isinstance(cached, dict) and cached.get("concepts"):
            if not prefer_currency or cached.get("reportCurrency") == prefer_currency:
                return cached

    cfg = _get_data_cfg(settings)
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
    try:
        _, raw = _http_fetch(
            url, headers=_sec_headers(settings), timeout=max(cfg["timeoutSec"], 15.0), retries=1, is_sec=True
        )
        full_cf = json.loads(raw.decode("utf-8"))
    except Exception:
        cached = _read_json_file(cache_path)
        return cached if isinstance(cached, dict) else None

    facts = full_cf.get("facts") or {}
    cutoff_year = dt.datetime.now(dt.timezone.utc).date().year - 6
    valid_forms = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "40-F"}

    curr_priority = ["USD", "CNY", "RMB", "HKD", "EUR", "GBP"]
    if prefer_currency:
        pc = prefer_currency.upper()
        curr_priority = [pc] + [c for c in curr_priority if c != pc]

    def _build_trimmed(min_year: int) -> dict[str, Any]:
        concepts: dict[str, list[dict[str, Any]]] = {}
        detected_std = "US_GAAP"
        detected_curr = prefer_currency or "USD"
        for field_name, tag_list in SEC_CORE_XBRL_MAP.items():
            picked_entries: list[dict[str, Any]] = []
            for ns in ("us-gaap", "ifrs-full", "dei"):
                ns_dict = facts.get(ns)
                if not isinstance(ns_dict, dict):
                    continue
                for tag in tag_list:
                    tag_obj = ns_dict.get(tag)
                    if not isinstance(tag_obj, dict):
                        continue
                    units = tag_obj.get("units") or {}
                    unit_key = None
                    if field_name in ("epsBasic", "epsDiluted"):
                        for c_pref in curr_priority:
                            for uk in units.keys():
                                if uk.upper().startswith(f"{c_pref}/"):
                                    unit_key = uk
                                    break
                            if unit_key:
                                break
                        if unit_key is None:
                            for uk in units.keys():
                                if "/shares" in uk.lower():
                                    unit_key = uk
                                    break
                    elif field_name == "sharesOutstanding":
                        for uk in ("shares", "pure"):
                            if uk in units:
                                unit_key = uk
                                break
                    else:
                        for uk in curr_priority:
                            if uk in units:
                                unit_key = uk
                                break
                        if unit_key is None and units:
                            unit_key = next(iter(units.keys()))

                    if not unit_key:
                        continue
                    if ns == "ifrs-full":
                        detected_std = "IFRS"
                    uk_curr = unit_key.split("/")[0].upper()
                    if uk_curr == "RMB":
                        uk_curr = "CNY"
                    if uk_curr in ("USD", "CNY", "HKD", "EUR", "GBP"):
                        detected_curr = uk_curr

                    for item in units.get(unit_key) or []:
                        form = str(item.get("form") or "")
                        if form not in valid_forms:
                            continue
                        end_d = _norm_date(item.get("end"))
                        if not end_d or int(end_d[:4]) < min_year:
                            continue
                        val = _clean_num(item.get("val"))
                        if val is None:
                            continue
                        picked_entries.append({
                            "s": _norm_date(item.get("start")),
                            "e": end_d,
                            "f": _norm_date(item.get("filed")),
                            "fm": form,
                            "fp": _clean_str(item.get("fp")),
                            "fy": _clean_int(item.get("fy")),
                            "v": val,
                        })
                    if picked_entries:
                        break
                if picked_entries:
                    break
            if picked_entries:
                # Deduplicate by (start, end, form) keeping latest filed
                dedup: dict[tuple[str | None, str, str], dict[str, Any]] = {}
                for ent in picked_entries:
                    k = (ent["s"], ent["e"], ent["fm"])
                    prev = dedup.get(k)
                    if prev is None or (ent["f"] or "") >= (prev["f"] or ""):
                        dedup[k] = ent
                concepts[field_name] = sorted(dedup.values(), key=lambda x: (x["e"], x["f"] or ""), reverse=True)[:24]
        return {
            "symbol": symbol,
            "cik": cik10,
            "accountingStandard": detected_std,
            "reportCurrency": detected_curr,
            "updatedTs": time.time(),
            "concepts": concepts,
        }

    trimmed = _build_trimmed(cutoff_year)
    # Enforce strict < 50KB disk budget
    while len(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) >= 48_000:
        cutoff_year += 1
        if cutoff_year >= dt.datetime.now(dt.timezone.utc).date().year:
            # Cap per-concept entries
            for k in list(trimmed["concepts"].keys()):
                trimmed["concepts"][k] = trimmed["concepts"][k][:8]
            break
        trimmed = _build_trimmed(cutoff_year)

    _atomic_write_json(cache_path, trimmed, compact=True)
    return trimmed


def _sec_facts_to_periods(trimmed: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert trimmed SEC XBRL companyfacts into sorted FinancialPeriod records."""
    concepts = trimmed.get("concepts") or {}
    curr = trimmed.get("reportCurrency") or "USD"
    std = trimmed.get("accountingStandard") or "US_GAAP"

    # Gather distinct (endDate, duration_class) from income/balance anchor facts
    # Prefer annual (FY ~330..395d) and YTD/quarterly (~70..290d)
    by_end: dict[str, dict[str, Any]] = {}

    def _duration_days(s: str | None, e: str) -> int | None:
        if not s:
            return None
        try:
            d1 = dt.date.fromisoformat(s)
            d2 = dt.date.fromisoformat(e)
            return (d2 - d1).days
        except ValueError:
            return None

    # Balance-sheet (instant) fields: start is None
    instant_fields = {
        "totalAssets", "totalLiabilities", "totalEquity", "parentEquity",
        "currentAssets", "currentLiabilities", "cashAndEquivalents",
        "shortTermDebt", "longTermDebt", "sharesOutstanding",
    }
    # Flow fields: start is not None
    flow_fields = {
        "revenue", "grossProfit", "operatingProfit", "netProfit",
        "epsBasic", "epsDiluted", "operatingCashFlow", "investingCashFlow",
        "financingCashFlow", "capex", "dividendsPaid",
    }

    # Index flow periods first (choose longest valid period <=395d for FY/YTD consistency,
    # or single-quarter ~90d if no YTD exists for that end date)
    for field in flow_fields:
        for ent in concepts.get(field) or []:
            end_d = ent["e"]
            days = _duration_days(ent.get("s"), end_d)
            if days is None or days < 60 or days > 400:
                continue
            form = ent.get("fm") or ""
            is_annual = form.startswith(("10-K", "20-F", "40-F")) and days >= 300
            is_ytd_or_q = form.startswith("10-Q") and days <= 295
            if not (is_annual or is_ytd_or_q):
                # Allow 20-F/6-K half-year
                if not (form.startswith("20-F") and days >= 150):
                    continue

            p = by_end.get(end_d)
            if p is None:
                p = _empty_period(end_d, curr, std)
                p["noticeDate"] = ent.get("f")
                p["startDate"] = ent.get("s")
                p["fiscalYear"] = ent.get("fy") or int(end_d[:4])
                if is_annual:
                    p["periodType"] = "FY"
                    p["isCumulative"] = True
                    p["reportTypeName"] = f"{p['fiscalYear']} FY (SEC)"
                else:
                    fp = (ent.get("fp") or "").upper()
                    if fp in ("Q1", "Q2", "Q3", "Q4"):
                        p["periodType"] = fp
                    elif days <= 115:
                        p["periodType"] = "Q1"
                    elif days <= 205:
                        p["periodType"] = "H1"
                    else:
                        p["periodType"] = "Q3"
                    p["isCumulative"] = days >= 130
                    p["reportTypeName"] = f"{p['fiscalYear']} {p['periodType']} (SEC)"
                p["_spanDays"] = days
                by_end[end_d] = p

            # Prefer matching span (e.g., YTD cumulative for Q2/Q3 or annual for FY)
            cur_span = p.get("_spanDays") or days
            if p.get(field) is None or (abs(days - cur_span) <= 15):
                val = abs(ent["v"]) if field == "capex" else ent["v"]
                p[field] = val
                if ent.get("f") and (p["noticeDate"] is None or ent["f"] > p["noticeDate"]):
                    p["noticeDate"] = ent["f"]

    # Attach instant balance-sheet facts by exact end date
    for field in instant_fields:
        for ent in concepts.get(field) or []:
            end_d = ent["e"]
            if end_d not in by_end:
                continue
            p = by_end[end_d]
            if p.get(field) is None:
                p[field] = ent["v"]

    periods: list[dict[str, Any]] = []
    for end_d in sorted(by_end.keys(), reverse=True)[:20]:
        p = by_end[end_d]
        p.pop("_spanDays", None)
        p.pop("dividendsPaid", None)
        # Derive FCF, totalDebt, ratios when missing
        if p["operatingCashFlow"] is not None and p["capex"] is not None:
            p["freeCashFlow"] = round(p["operatingCashFlow"] - abs(p["capex"]), 2)
        st_d = p["shortTermDebt"] or 0.0
        lt_d = p["longTermDebt"] or 0.0
        if p["shortTermDebt"] is not None or p["longTermDebt"] is not None:
            p["totalDebt"] = round(st_d + lt_d, 2)
        if p["revenue"] and p["revenue"] > 0:
            if p["grossProfit"] is not None:
                p["grossMarginPct"] = round(p["grossProfit"] / p["revenue"] * 100.0, 4)
            if p["netProfit"] is not None:
                p["netMarginPct"] = round(p["netProfit"] / p["revenue"] * 100.0, 4)
        if p["totalAssets"] and p["totalAssets"] > 0:
            if p["totalLiabilities"] is not None:
                p["debtToAssetPct"] = round(p["totalLiabilities"] / p["totalAssets"] * 100.0, 4)
            if p["netProfit"] is not None:
                p["roaPct"] = round(p["netProfit"] / p["totalAssets"] * 100.0, 4)
        eq = p["parentEquity"] or p["totalEquity"]
        if eq and eq > 0 and p["netProfit"] is not None:
            p["roePct"] = round(p["netProfit"] / eq * 100.0, 4)
        if p["currentLiabilities"] and p["currentLiabilities"] > 0 and p["currentAssets"] is not None:
            p["currentRatio"] = round(p["currentAssets"] / p["currentLiabilities"], 4)
        if eq and p["sharesOutstanding"] and p["sharesOutstanding"] > 0:
            p["bps"] = round(eq / p["sharesOutstanding"], 4)
        periods.append(p)
    return periods


def _fetch_us_fundamentals(
    resolved: dict[str, Any],
    settings: dict[str, Any],
    allow_cache: bool,
    sector_hint: str | None,
) -> tuple[dict[str, Any], str | None]:
    """
    US fundamentals:
      L1: Eastmoney RPT_USF10_FN_GMAININDICATOR (general), plus IMAININDICATOR / BMAININDICATOR for insurance/bank.
      L2 (auto-triggered for financials OR empty Eastmoney OR to enrich Balance Sheet/OCF/Capex): SEC EDGAR companyfacts (<50KB cache).
    """
    cfg = _get_data_cfg(settings)
    timeout = cfg["timeoutSec"]
    em_code = resolved["code"].replace(".", "_")
    org_type_hint: str | None = None

    em_rows: list[dict[str, Any]] = []
    em_table = "RPT_USF10_FN_GMAININDICATOR"
    tables_to_try = ["RPT_USF10_FN_GMAININDICATOR", "RPT_USF10_FN_IMAININDICATOR", "RPT_USF10_FN_BMAININDICATOR"]
    if sector_hint == "INSURANCE":
        tables_to_try = ["RPT_USF10_FN_IMAININDICATOR", "RPT_USF10_FN_GMAININDICATOR"]
    elif sector_hint == "BANK":
        tables_to_try = ["RPT_USF10_FN_BMAININDICATOR", "RPT_USF10_FN_GMAININDICATOR"]

    for tbl in tables_to_try:
        try:
            rows = _em_datacenter_get(tbl, f'(SECURITY_CODE="{em_code}")', "REPORT_DATE", 40, timeout)
            if rows:
                em_rows = rows
                em_table = tbl
                break
        except Exception:
            continue

    em_periods: dict[str, dict[str, Any]] = {}
    em_priority: dict[str, int] = {}
    rep_curr = "USD"
    acc_std = "US_GAAP"

    for row in em_rows:
        rd = _norm_date(row.get("REPORT_DATE"))
        if not rd:
            continue
        dtc = _clean_str(row.get("DATE_TYPE_CODE")) or ""
        dt_lbl = _clean_str(row.get("DATE_TYPE")) or ""
        rt_lbl = _clean_str(row.get("REPORT_TYPE")) or ""
        # Prioritize cumulative YTD/FY rows (001=FY, 002=Q6/H1, 003=Q1, 004=Q9/Q3) over standalone Q2/Q3/Q4 (006/007/008)
        prio = 2 if dtc in ("001", "002", "003", "004") else 1
        if rd in em_periods and em_priority.get(rd, 0) >= prio:
            continue
        if org_type_hint is None:
            org_type_hint = _clean_str(row.get("ORGTYPE"))
        curr = _norm_currency(row.get("CURRENCY_ABBR") or row.get("CURRENCY"), "USD")
        std = _norm_accounting_std(
            row.get("ACCOUNTING_STANDARDS") or row.get("ACCOUNT_STANDARD_NAME"), "US"
        )
        if not em_periods:
            rep_curr = curr
            acc_std = std
        p = _empty_period(rd, curr, std)
        p["noticeDate"] = _norm_date(row.get("NOTICE_DATE"))
        p["startDate"] = _norm_date(row.get("START_DATE"))
        p["reportTypeName"] = _clean_str(row.get("REPORT_DATA_TYPE")) or rt_lbl
        if dtc == "001" or "FY" in rt_lbl or "年报" in dt_lbl:
            p["periodType"] = "FY"
            p["isCumulative"] = True
        elif dtc == "002" or "Q6" in rt_lbl or "中报" in (p["reportTypeName"] or ""):
            p["periodType"] = "H1"
            p["isCumulative"] = True
        elif dtc == "004" or "Q9" in rt_lbl or "三季" in (p["reportTypeName"] or ""):
            p["periodType"] = "Q3"
            p["isCumulative"] = True
        elif dtc == "003" or "Q1" in rt_lbl or "一季" in (p["reportTypeName"] or ""):
            p["periodType"] = "Q1"
            p["isCumulative"] = True
        else:
            p["periodType"] = "OTHER"
            p["isCumulative"] = "累计" in dt_lbl or "年报" in dt_lbl

        p["revenue"] = _clean_num(row.get("OPERATE_INCOME")) or _clean_num(row.get("TOTAL_INCOME"))
        p["grossProfit"] = _clean_num(row.get("GROSS_PROFIT"))
        p["netProfit"] = _clean_num(row.get("PARENT_HOLDER_NETPROFIT"))
        p["epsBasic"] = _clean_num(row.get("BASIC_EPS")) or _clean_num(row.get("BASIC_EPS_CS"))
        p["epsDiluted"] = _clean_num(row.get("DILUTED_EPS"))
        p["grossMarginPct"] = _round_opt(_clean_num(row.get("GROSS_PROFIT_RATIO")), 4)
        p["netMarginPct"] = _round_opt(_clean_num(row.get("NET_PROFIT_RATIO")), 4)
        p["roePct"] = _round_opt(_clean_num(row.get("ROE_AVG")) or _clean_num(row.get("ROE")), 4)
        p["roaPct"] = _round_opt(_clean_num(row.get("ROA")), 4)
        p["debtToAssetPct"] = _round_opt(_clean_num(row.get("DEBT_ASSET_RATIO")) or _clean_num(row.get("DEBT_RATIO")), 4)
        p["currentRatio"] = _round_opt(_clean_num(row.get("CURRENT_RATIO")), 4)
        p["quickRatio"] = _round_opt(_clean_num(row.get("SPEED_RATIO")), 4)
        p["revenueYoyPct"] = _round_opt(_clean_num(row.get("OPERATE_INCOME_YOY")) or _clean_num(row.get("TOTAL_INCOME_YOY")), 4)
        p["netProfitYoyPct"] = _round_opt(_clean_num(row.get("PARENT_HOLDER_NETPROFIT_YOY")), 4)
        p["epsYoyPct"] = _round_opt(_clean_num(row.get("BASIC_EPS_YOY")) or _clean_num(row.get("BASIC_EPS_CS_YOY")), 4)
        em_periods[rd] = p
        em_priority[rd] = prio

    # L2 SEC EDGAR companyfacts (for financial stocks, empty Eastmoney, or BalanceSheet/OCF/Capex enrichment)
    sec_cfg_req = _sec_config_required(settings)
    cik10 = resolved.get("cik")
    if not cik10 and not sec_cfg_req:
        sec_map = _load_sec_tickers(settings, allow_network=True)
        cik10 = sec_map.get(resolved["code"]) or sec_map.get(resolved["code"].replace(".", "-"))
        if cik10:
            resolved["cik"] = cik10
            _registry_update(resolved["symbol"], {"cik": cik10})

    sec_periods: list[dict[str, Any]] = []
    if cik10 and not sec_cfg_req:
        trimmed = _fetch_and_trim_sec_companyfacts(
            resolved["symbol"], cik10, settings, allow_cache, prefer_currency=rep_curr if em_periods else None
        )
        if trimmed:
            sec_periods = _sec_facts_to_periods(trimmed)

    # Fuse Eastmoney + SEC XBRL
    if em_periods and sec_periods:
        sec_by_date = {p["reportDate"]: p for p in sec_periods}
        for rd, ep in em_periods.items():
            # Match exact reportDate or within +-5 days (52/53-week fiscal calendars)
            sp = sec_by_date.get(rd)
            if sp is None:
                try:
                    d0 = dt.date.fromisoformat(rd)
                    for sd, cand in sec_by_date.items():
                        if abs((dt.date.fromisoformat(sd) - d0).days) <= 7:
                            sp = cand
                            break
                except ValueError:
                    pass
            if sp:
                # Only merge monetary fields if same currency (avoid mixing CNY EM with USD SEC or vice versa)
                same_curr = sp["reportCurrency"] == ep["reportCurrency"]
                for fld in (
                    "totalAssets", "totalLiabilities", "totalEquity", "parentEquity",
                    "currentAssets", "currentLiabilities", "cashAndEquivalents",
                    "shortTermDebt", "longTermDebt", "totalDebt", "sharesOutstanding",
                    "operatingCashFlow", "investingCashFlow", "financingCashFlow",
                    "capex", "freeCashFlow", "operatingProfit", "bps",
                ):
                    if ep.get(fld) is None and sp.get(fld) is not None and same_curr:
                        ep[fld] = sp[fld]
                if ep["noticeDate"] is None and sp.get("noticeDate"):
                    ep["noticeDate"] = sp["noticeDate"]
        history = [em_periods[d] for d in sorted(em_periods.keys(), reverse=True)][:20]
        source_name = f"eastmoney_us_f10+sec_edgar" if em_table == "RPT_USF10_FN_GMAININDICATOR" else "eastmoney_us_fin+sec_edgar"
    elif sec_periods:
        history = sec_periods[:20]
        rep_curr = history[0]["reportCurrency"]
        acc_std = history[0]["accountingStandard"]
        source_name = "sec_edgar_companyfacts"
    elif em_periods:
        history = [em_periods[d] for d in sorted(em_periods.keys(), reverse=True)][:20]
        source_name = "eastmoney_us_f10"
    elif sec_cfg_req:
        return ({
            "status": "config_required",
            "source": "sec_edgar",
            "reason": "sec_user_agent_config_required",
            "accountingStandard": "US_GAAP",
            "reportCurrency": None,
            "currencyMismatchWithQuote": False,
            "latest": None,
            "history": [],
        }, org_type_hint)
    else:
        return ({
            "status": "unavailable",
            "source": "eastmoney_us_f10",
            "reason": "no_us_fundamental_records",
            "accountingStandard": "US_GAAP",
            "reportCurrency": None,
            "currencyMismatchWithQuote": False,
            "latest": None,
            "history": [],
        }, org_type_hint)

    return ({
        "status": "ok",
        "source": source_name,
        "reason": None,
        "accountingStandard": acc_std,
        "reportCurrency": rep_curr,
        "currencyMismatchWithQuote": rep_curr != "USD",
        "latest": history[0] if history else None,
        "history": history,
    }, org_type_hint)


def _fetch_fundamentals_for_symbol(
    resolved: dict[str, Any],
    quote: dict[str, Any] | None,
    fx_rates: dict[str, Any] | None,
    settings: dict[str, Any],
    allow_cache: bool,
    sector_hint: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    sym = resolved["symbol"]
    if resolved["assetType"] in ("ETF", "INDEX"):
        return ({
            "status": "not_applicable",
            "source": None,
            "reason": f"{resolved['assetType']} has no corporate financial statements",
            "accountingStandard": None,
            "reportCurrency": None,
            "currencyMismatchWithQuote": False,
            "latest": None,
            "history": [],
        }, None)

    cache_path = FUND_CACHE_DIR / f"{_safe_cache_stem(sym)}.json"
    if allow_cache and _is_fresh(cache_path, 24 * 3600):
        cached = _read_json_file(cache_path)
        if isinstance(cached, dict) and isinstance(cached.get("bundle"), dict):
            return cached["bundle"], cached.get("orgType")

    cfg = _get_data_cfg(settings)
    market = resolved["market"]
    if market == "CN":
        bundle, org_type = _fetch_cn_fundamentals(resolved, cfg["timeoutSec"])
    elif market == "HK":
        bundle, org_type = _fetch_hk_fundamentals(resolved, quote, fx_rates, cfg["timeoutSec"])
    else:
        bundle, org_type = _fetch_us_fundamentals(resolved, settings, allow_cache, sector_hint)

    if bundle.get("status") == "ok":
        _atomic_write_json(
            cache_path,
            {"symbol": sym, "updatedTs": time.time(), "orgType": org_type, "bundle": bundle},
            compact=True,
        )
    elif allow_cache:
        cached = _read_json_file(cache_path)
        if isinstance(cached, dict) and isinstance(cached.get("bundle"), dict):
            return cached["bundle"], cached.get("orgType")

    return bundle, org_type


# ==============================================================================
# Official Announcements + Zero-LLM 4-Category Classifier + US titleZh
# ==============================================================================


_RE_EARNINGS = re.compile(
    r"(年报|年度报告|年度业绩|中期报告|中报|中期业绩|半年报|半年度报告|季报|季度报告|季度业绩|"
    r"业绩预告|业绩快报|业绩公告|盈利警告|盈利喜讯|盈喜|盈警|财务报告|未经审核|"
    r"業績|年報|中報|季報|財務報告|年度報告|中期報告|季度報告|盈利預告|10-K|10-Q|20-F|40-F)",
    re.IGNORECASE,
)
_RE_DIV_BUYBACK = re.compile(
    r"(分红|派息|股息|权益分派|利润分配|回购|購回|股份回购|注销股份|註銷股份|派发|派發|"
    r"末期股息|中期股息|特别股息|特別股息|除净|除淨|除权|派现|dividend|repurchase|buyback)",
    re.IGNORECASE,
)
_RE_CORP_ACTION = re.compile(
    r"(增发|定增|配股|配售|供股|拆股|合股|并购|收购|收購|出售|重组|重組|股权激励|購股權|股票期权|"
    r"限制性股票|可转债|可換股|发债|發債|股东大会|股東大會|董事会|董事會|监事会|高管|董事|辞职|辭任|"
    r"委任|变更|變更|停牌|复牌|復牌|关联交易|關連交易|担保|擔保|增持|减持|質押|质押|解禁|要约|私有化|分拆|DEF 14A)",
    re.IGNORECASE,
)


def _classify_announcement(title: str, form_type: str | None = None, sec_items: list[str] | None = None) -> str:
    ft = (form_type or "").upper()
    items = set(sec_items or [])
    if ft.startswith(("10-K", "10-Q", "20-F", "40-F")) or "2.02" in items:
        return "EARNINGS"
    if _RE_EARNINGS.search(title):
        return "EARNINGS"
    if _RE_DIV_BUYBACK.search(title):
        return "DIVIDEND_BUYBACK"
    if ft in ("DEF 14A", "DEFA14A") or bool(items & {"1.01", "1.02", "2.01", "3.02", "5.01", "5.02", "5.03", "5.07", "7.01"}):
        return "CORPORATE_ACTION"
    if _RE_CORP_ACTION.search(title):
        return "CORPORATE_ACTION"
    return "OTHER"


def _strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()


def _resolve_cninfo_org_id(code: str, symbol: str, timeout: float) -> str | None:
    cached = _registry_get(symbol)
    if cached and cached.get("cninfoOrgId"):
        return str(cached["cninfoOrgId"])
    try:
        form = urllib.parse.urlencode({"keyWord": code, "maxNum": 5}).encode("utf-8")
        _, raw = _http_fetch(
            "https://www.cninfo.com.cn/new/information/topSearch/query",
            headers={
                "Referer": "https://www.cninfo.com.cn/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data=form,
            timeout=timeout,
            retries=1,
        )
        arr = json.loads(raw.decode("utf-8"))
        if isinstance(arr, list):
            for it in arr:
                if str(it.get("code") or "") == code and it.get("orgId"):
                    org_id = str(it["orgId"])
                    _registry_update(symbol, {"cninfoOrgId": org_id})
                    return org_id
    except Exception:
        pass
    return None


def _fetch_cn_announcements(resolved: dict[str, Any], timeout: float) -> dict[str, Any]:
    code = resolved["code"]
    sym = resolved["symbol"]
    ex = sym.split(":")[0]
    col = {"SH": "sse", "SZ": "szse", "BJ": "bj"}.get(ex, "sse")

    # CN ETFs: Eastmoney Fund Announcements API (official fund filings)
    if resolved["assetType"] == "ETF":
        try:
            url = f"https://api.fund.eastmoney.com/f10/JJGG?fundCode={code}&pageIndex=1&pageSize=15&type=0"
            _, raw = _http_fetch(url, headers={"Referer": "https://fundf10.eastmoney.com/"}, timeout=timeout, retries=1)
            rows = (json.loads(raw.decode("utf-8")).get("Data")) or []
            items: list[dict[str, Any]] = []
            for a in rows[:15]:
                title = _strip_html(str(a.get("TITLE") or ""))
                if not title:
                    continue
                d_str = _norm_date(a.get("PUBLISHDATEDesc") or a.get("PUBLISHDATE")) or dt.datetime.now(dt.timezone.utc).date().isoformat()
                aid = _clean_str(a.get("ID")) or f"{code}_{d_str}_{len(items)}"
                items.append({
                    "id": aid,
                    "title": title,
                    "titleZh": title,
                    "category": _classify_announcement(title),
                    "formType": "FUND_ANN",
                    "date": d_str,
                    "url": f"https://pdf.dfcfw.com/pdf/H2_{aid}_1.pdf" if aid.startswith("AN") else f"https://fundf10.eastmoney.com/jjgg_{code}_1.html",
                    "docFormat": "PDF" if aid.startswith("AN") else "HTML",
                    "lang": "ZH",
                })
            if items:
                return {"status": "ok", "source": "eastmoney_fund_ann", "items": items}
        except Exception:
            pass

    # L1: CNINFO (skip CNINFO stock query for ETFs if topSearch doesn't return stock orgId)
    org_id = _resolve_cninfo_org_id(code, sym, timeout)
    if org_id:
        try:
            form = urllib.parse.urlencode({
                "pageNum": 1,
                "pageSize": 15,
                "tabName": "fulltext",
                "stock": f"{code},{org_id}",
                "column": col,
                "isHLtitle": "true",
            }).encode("utf-8")
            _, raw = _http_fetch(
                "https://www.cninfo.com.cn/new/hisAnnouncement/query",
                headers={
                    "Referer": "https://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "X-Requested-With": "XMLHttpRequest",
                },
                data=form,
                timeout=timeout,
                retries=1,
            )
            anns = json.loads(raw.decode("utf-8")).get("announcements") or []
            items: list[dict[str, Any]] = []
            for a in anns[:15]:
                title = _strip_html(str(a.get("announcementTitle") or ""))
                if not title:
                    continue
                ts_ms = _clean_num(a.get("announcementTime"))
                d_str = (
                    (dt.datetime.fromtimestamp(ts_ms / 1000.0, tz=dt.timezone.utc) + dt.timedelta(hours=8)).date().isoformat()
                    if ts_ms
                    else dt.datetime.now(dt.timezone.utc).date().isoformat()
                )
                adj = _clean_str(a.get("adjunctUrl"))
                url = f"https://static.cninfo.com.cn/{adj.lstrip('/')}" if adj else None
                doc_fmt = str(a.get("adjunctType") or "PDF").upper()
                if doc_fmt not in ("PDF", "HTML", "TXT"):
                    doc_fmt = "PDF" if (adj and adj.lower().endswith(".pdf")) else "OTHER"
                items.append({
                    "id": str(a.get("announcementId") or f"{code}_{d_str}_{len(items)}"),
                    "title": title,
                    "titleZh": title,
                    "category": _classify_announcement(title),
                    "formType": "CNINFO",
                    "date": d_str,
                    "url": url,
                    "docFormat": doc_fmt,
                    "lang": "ZH",
                })
            if items:
                return {"status": "ok", "source": "cninfo", "items": items}
        except Exception:
            pass

    # L2: Eastmoney announcements (also works great for CN ETFs with ann_type=F or A)
    for ann_type in (["F", "A"] if resolved["assetType"] == "ETF" else ["A"]):
        try:
            url = (
                "https://np-anotice-stock.eastmoney.com/api/security/ann"
                f"?sr=-1&page_size=15&page_index=1&ann_type={ann_type}&stock_list={code}"
            )
            _, raw = _http_fetch(url, headers={"Referer": "https://data.eastmoney.com/"}, timeout=timeout, retries=1)
            lst = ((json.loads(raw.decode("utf-8")).get("data") or {}).get("list")) or []
            items = []
            for a in lst[:15]:
                title = _strip_html(str(a.get("title") or a.get("title_ch") or ""))
                if not title:
                    continue
                d_str = _norm_date(a.get("notice_date")) or dt.datetime.now(dt.timezone.utc).date().isoformat()
                art_code = _clean_str(a.get("art_code")) or f"{code}_{d_str}_{len(items)}"
                cols = a.get("columns") or []
                col_name = _clean_str(cols[0].get("column_name")) if (cols and isinstance(cols[0], dict)) else None
                items.append({
                    "id": art_code,
                    "title": title,
                    "titleZh": title,
                    "category": _classify_announcement(f"{title} {col_name or ''}"),
                    "formType": col_name or "EASTMONEY",
                    "date": d_str,
                    "url": f"https://data.eastmoney.com/notices/detail/{code}/{art_code}.html",
                    "docFormat": "HTML",
                    "lang": "ZH",
                })
            if items:
                return {"status": "ok", "source": "eastmoney_ann", "items": items}
        except Exception:
            continue

    return {"status": "unavailable", "source": "cninfo", "items": []}


def _parse_hkex_activestock_payload(data: Any) -> dict[str, int]:
    """Parse HKEX activestock_sehk_e.json list or compact cached dict into {code5: stockId}."""
    mapping: dict[str, int] = {}
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            raw_c = str(item.get("c") or "").strip()
            sid = _clean_int(item.get("i"))
            if raw_c.isdigit() and sid and sid > 0:
                mapping.setdefault(raw_c.zfill(5), sid)
    elif isinstance(data, dict):
        src = data.get("stocks") if isinstance(data.get("stocks"), dict) else data
        for k, v in src.items():
            if not isinstance(k, str):
                continue
            raw_c = k.strip()
            sid = _clean_int(v)
            if raw_c.isdigit() and sid and sid > 0:
                mapping[raw_c.zfill(5)] = sid
    return mapping


def _load_hkex_activestock_map(timeout: float, allow_network: bool = True) -> dict[str, int]:
    """Load HKEX full active SEHK stockId map from activestock_sehk_e.json (TTL 7 days)."""
    global _HKEX_STOCK_MAP_MEM
    with _HKEX_STOCK_MAP_LOCK:
        if _HKEX_STOCK_MAP_MEM is not None:
            return _HKEX_STOCK_MAP_MEM
        if _is_fresh(HKEX_ACTIVESTOCK_PATH, 7 * 86400):
            cached = _parse_hkex_activestock_payload(_read_json_file(HKEX_ACTIVESTOCK_PATH))
            if cached:
                _HKEX_STOCK_MAP_MEM = cached
                return _HKEX_STOCK_MAP_MEM
        if not allow_network:
            return _parse_hkex_activestock_payload(_read_json_file(HKEX_ACTIVESTOCK_PATH))

        try:
            _, raw = _http_fetch(
                "https://www1.hkexnews.hk/ncms/script/eds/activestock_sehk_e.json",
                headers={"Referer": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"},
                timeout=max(timeout, 12.0),
                retries=1,
            )
            parsed = _parse_hkex_activestock_payload(json.loads(raw.decode("utf-8")))
            if parsed:
                _HKEX_STOCK_MAP_MEM = parsed
                _atomic_write_json(HKEX_ACTIVESTOCK_PATH, parsed, compact=True)
                return parsed
        except Exception:
            pass

        stale = _parse_hkex_activestock_payload(_read_json_file(HKEX_ACTIVESTOCK_PATH))
        if stale:
            _HKEX_STOCK_MAP_MEM = stale
            return stale
        return {}


def _resolve_hkex_stock_id(code5: str, symbol: str, timeout: float) -> int | None:
    """Resolve HKEX stockId: L1 activestock_sehk_e.json (7d cache) -> L2 registry -> L3 prefix.do."""
    stock_map = _load_hkex_activestock_map(timeout, allow_network=True)
    hkex_stock_id = stock_map.get(code5)
    if hkex_stock_id:
        _registry_update(symbol, {"hkexStockId": hkex_stock_id})
        return hkex_stock_id

    cached = _registry_get(symbol)
    if cached and cached.get("hkexStockId"):
        return _clean_int(cached.get("hkexStockId"))

    try:
        url1 = f"https://www1.hkexnews.hk/search/prefix.do?callback=cb&lang=ZH&type=A&name={code5}&market=SEHK"
        _, raw1 = _http_fetch(
            url1,
            headers={"Referer": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"},
            timeout=timeout,
            retries=1,
        )
        txt = raw1.decode("utf-8", errors="replace")
        l_idx, r_idx = txt.find("("), txt.rfind(")")
        if l_idx != -1 and r_idx > l_idx:
            jobj = json.loads(txt[l_idx + 1:r_idx])
            for s_info in jobj.get("stockInfo") or []:
                if str(s_info.get("code") or "").zfill(5) == code5 and s_info.get("stockId"):
                    hkex_stock_id = int(s_info["stockId"])
                    _registry_update(symbol, {"hkexStockId": hkex_stock_id})
                    return hkex_stock_id
    except Exception:
        pass
    return None


def _fetch_hk_announcements(resolved: dict[str, Any], timeout: float) -> dict[str, Any]:
    """HK official announcements via HKEXnews (activestock_sehk_e.json -> prefix.do fallback -> titleSearchServlet.do)."""
    code5 = resolved["code"]
    sym = resolved["symbol"]
    hkex_stock_id = _resolve_hkex_stock_id(code5, sym, timeout)

    if not hkex_stock_id:
        return {"status": "unavailable", "source": "hkexnews", "items": []}

    today = dt.datetime.now(dt.timezone.utc).date()
    from_d = (today - dt.timedelta(days=365)).strftime("%Y%m%d")
    to_d = today.strftime("%Y%m%d")
    qs = urllib.parse.urlencode({
        "sortDir": 0,
        "sortByOptions": "DateTime",
        "category": 0,
        "market": "SEHK",
        "stockId": hkex_stock_id,
        "documentType": -1,
        "fromDate": from_d,
        "toDate": to_d,
        "title": "",
        "searchType": 0,
        "t1code": -2,
        "t2Gcode": -2,
        "t2code": -2,
        "rowRange": 15,
        "lang": "ZH",
    })
    try:
        _, raw2 = _http_fetch(
            f"https://www1.hkexnews.hk/search/titleSearchServlet.do?{qs}",
            headers={"Referer": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"},
            timeout=timeout,
            retries=1,
        )
        d2 = json.loads(raw2.decode("utf-8"))
        res_raw = d2.get("result")
        rows = json.loads(res_raw) if isinstance(res_raw, str) else (res_raw or [])
        items: list[dict[str, Any]] = []
        for a in rows[:15]:
            title = _strip_html(str(a.get("TITLE") or ""))
            long_t = _strip_html(str(a.get("LONG_TEXT") or ""))
            if not title and long_t:
                title = long_t
            if not title:
                continue
            # Parse DATE_TIME "18/12/2026 19:43" -> "2026-12-18"
            dt_raw = str(a.get("DATE_TIME") or "").strip()
            m_dt = re.match(r"^(\d{2})/(\d{2})/(\d{4})", dt_raw)
            d_str = f"{m_dt.group(3)}-{m_dt.group(2)}-{m_dt.group(1)}" if m_dt else today.isoformat()
            flink = _clean_str(a.get("FILE_LINK"))
            url = f"https://www1.hkexnews.hk{flink}" if (flink and flink.startswith("/")) else flink
            ft = str(a.get("FILE_TYPE") or "PDF").upper()
            if ft not in ("PDF", "HTML", "TXT"):
                ft = "PDF" if (url and url.lower().endswith(".pdf")) else "OTHER"
            items.append({
                "id": str(a.get("NEWS_ID") or f"{code5}_{d_str}_{len(items)}"),
                "title": title,
                "titleZh": title,
                "category": _classify_announcement(f"{title} {long_t}"),
                "formType": long_t[:40] if long_t else "HKEX",
                "date": d_str,
                "url": url,
                "docFormat": ft,
                "lang": "ZH",
            })
        return {"status": "ok", "source": "hkexnews", "items": items}
    except Exception:
        return {"status": "unavailable", "source": "hkexnews", "items": []}


def _fetch_us_announcements_and_sic(
    resolved: dict[str, Any], settings: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    US official announcements via SEC EDGAR submissions API.
    Simultaneously extracts sic / sicDescription / foreign-issuer (ADR) signal with ZERO extra requests!
    """
    sec_meta: dict[str, Any] = {}
    if resolved["assetType"] == "ETF":
        return {"status": "not_applicable", "source": "sec_edgar", "items": []}, sec_meta
    if _sec_config_required(settings):
        return {"status": "config_required", "source": "sec_edgar", "items": []}, sec_meta

    cik10 = resolved.get("cik")
    if not cik10:
        sec_map = _load_sec_tickers(settings, allow_network=True)
        cik10 = sec_map.get(resolved["code"]) or sec_map.get(resolved["code"].replace(".", "-"))
        if cik10:
            resolved["cik"] = cik10
            _registry_update(resolved["symbol"], {"cik": cik10})
    if not cik10:
        return {"status": "unavailable", "source": "sec_edgar", "items": []}, sec_meta

    cfg = _get_data_cfg(settings)
    url = f"https://data.sec.gov/submissions/CIK{cik10}.json"
    try:
        _, raw = _http_fetch(
            url, headers=_sec_headers(settings), timeout=cfg["timeoutSec"], retries=1, is_sec=True
        )
        sub = json.loads(raw.decode("utf-8"))
    except Exception:
        return {"status": "unavailable", "source": "sec_edgar", "items": []}, sec_meta

    sic = _clean_str(sub.get("sic"))
    sic_desc = _clean_str(sub.get("sicDescription"))
    if sic:
        sec_meta["sic"] = sic
        sec_meta["sicDescription"] = sic_desc

    rec = (sub.get("filings") or {}).get("recent") or {}
    forms = rec.get("form") or []
    dates = rec.get("filingDate") or []
    acc_nums = rec.get("accessionNumber") or []
    prim_docs = rec.get("primaryDocument") or []
    prim_descs = rec.get("primaryDocDescription") or []
    items_arr = rec.get("items") or []

    high_signal = {
        "10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A",
        "20-F", "20-F/A", "6-K", "6-K/A", "40-F", "DEF 14A",
    }
    has_foreign_form = False
    out_items: list[dict[str, Any]] = []
    cik_int = int(cik10)

    for i, fm in enumerate(forms):
        fm_s = str(fm or "").strip()
        if fm_s in ("20-F", "6-K", "20-F/A", "6-K/A"):
            has_foreign_form = True
        if fm_s not in high_signal:
            continue
        f_date = _norm_date(dates[i] if i < len(dates) else None)
        if not f_date:
            continue
        acc = str(acc_nums[i] if i < len(acc_nums) else "")
        pdoc = str(prim_docs[i] if i < len(prim_docs) else "")
        pdesc = _clean_str(prim_descs[i] if i < len(prim_descs) else None) or fm_s
        raw_items = items_arr[i] if i < len(items_arr) else []
        if isinstance(raw_items, str):
            sec_item_list = [x.strip() for x in raw_items.split(",") if x.strip()]
        elif isinstance(raw_items, list):
            sec_item_list = [str(x).strip() for x in raw_items if str(x).strip()]
        else:
            sec_item_list = []

        # Deterministic English title & Chinese titleZh
        base_zh = SEC_FORM_TITLES_ZH.get(fm_s, f"SEC 公告 ({fm_s})")
        if fm_s.startswith("8-K") and sec_item_list:
            zh_parts = [SEC_8K_ITEMS_ZH[it] for it in sec_item_list if it in SEC_8K_ITEMS_ZH]
            title_zh = f"{base_zh}: {'、'.join(zh_parts[:3])}" if zh_parts else base_zh
            title_en = f"{fm_s} - Items {', '.join(sec_item_list)}" + (f" ({pdesc})" if pdesc and pdesc != fm_s else "")
        else:
            title_zh = base_zh
            title_en = f"{fm_s} - {pdesc}" if (pdesc and pdesc != fm_s) else fm_s

        acc_nodash = acc.replace("-", "")
        doc_url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{pdoc}"
            if (acc_nodash and pdoc)
            else f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik10}"
        )
        doc_fmt = "HTML" if pdoc.lower().endswith((".htm", ".html")) else ("PDF" if pdoc.lower().endswith(".pdf") else "TXT")
        out_items.append({
            "id": acc or f"{resolved['code']}_{f_date}_{len(out_items)}",
            "title": title_en,
            "titleZh": title_zh,
            "category": _classify_announcement(title_en, fm_s, sec_item_list),
            "formType": fm_s,
            "date": f_date,
            "url": doc_url,
            "docFormat": doc_fmt,
            "lang": "EN",
        })
        if len(out_items) >= 15:
            break

    sec_meta["isForeignIssuer"] = has_foreign_form
    return {"status": "ok", "source": "sec_edgar", "items": out_items}, sec_meta


def _fetch_announcements_for_symbol(
    resolved: dict[str, Any], settings: dict[str, Any], allow_cache: bool
) -> tuple[dict[str, Any], dict[str, Any]]:
    sym = resolved["symbol"]
    if resolved["assetType"] == "INDEX":
        return {"status": "not_applicable", "source": None, "items": []}, {}
    if resolved["market"] == "US" and resolved["assetType"] != "ETF" and _sec_config_required(settings):
        return {"status": "config_required", "source": "sec_edgar", "items": []}, {}

    cache_path = ANN_CACHE_DIR / f"{_safe_cache_stem(sym)}.json"
    if allow_cache and _is_fresh(cache_path, 6 * 3600):
        cached = _read_json_file(cache_path)
        if isinstance(cached, dict) and isinstance(cached.get("bundle"), dict):
            return cached["bundle"], cached.get("secMeta") or {}

    cfg = _get_data_cfg(settings)
    market = resolved["market"]
    sec_meta: dict[str, Any] = {}
    if market == "CN":
        bundle = _fetch_cn_announcements(resolved, cfg["timeoutSec"])
    elif market == "HK":
        bundle = _fetch_hk_announcements(resolved, cfg["timeoutSec"])
    else:
        bundle, sec_meta = _fetch_us_announcements_and_sic(resolved, settings)

    if bundle.get("status") in ("ok", "not_applicable"):
        _atomic_write_json(
            cache_path,
            {"symbol": sym, "updatedTs": time.time(), "secMeta": sec_meta, "bundle": bundle},
            compact=True,
        )
    elif allow_cache and bundle.get("status") != "config_required":
        cached = _read_json_file(cache_path)
        if isinstance(cached, dict) and isinstance(cached.get("bundle"), dict):
            return cached["bundle"], cached.get("secMeta") or {}

    return bundle, sec_meta


# ==============================================================================
# CN ETF / QDII Realtime IOPV & NAV (Eastmoney Tiantian FundMNFInfo)
# ==============================================================================


def _parse_fund_mnf_item(item: dict[str, Any], exp: dict[str, Any]) -> dict[str, Any]:
    gsz = _clean_num(item.get("GSZ"))
    nav = _clean_num(item.get("NAV"))
    gztime = _clean_str(item.get("GZTIME"))
    pdate = _clean_str(item.get("PDATE"))

    if gsz is not None and gsz > 0:
        return {
            "iopv": round(gsz, 4),
            "navDate": _norm_date(gztime) or _norm_date(pdate) or _norm_date(exp.get("GZTIME")),
            "navStatus": "REALTIME_IOPV",
        }
    if nav is not None and nav > 0:
        return {
            "iopv": round(nav, 4),
            "navDate": _norm_date(pdate) or _norm_date(exp.get("FSRQ")),
            "navStatus": "T-1_NAV",
        }
    return {"iopv": None, "navDate": None, "navStatus": "UNAVAILABLE"}


def _fetch_cn_etf_nav(code6: str, timeout: float) -> dict[str, Any]:
    """
    Fetch CN ETF / QDII realtime estimated NAV (GSZ) or latest unit NAV (NAV)
    via Eastmoney Tiantian mobile endpoint FundMNFInfo (requires mobile User-Agent).
    """
    unavailable = {"iopv": None, "navDate": None, "navStatus": "UNAVAILABLE"}
    if not code6 or not re.match(r"^\d{6}$", code6):
        return unavailable
    url = (
        "https://fundmobapi.eastmoney.com/FundMNewApi/FundMNFInfo"
        f"?plat=Android&appType=ttjj&product=EFund&Version=1&deviceid=1&Fcodes={code6}"
    )
    try:
        _, raw = _http_fetch(
            url,
            headers={"User-Agent": "okhttp/3.12.13"},
            timeout=min(timeout, 8.0),
            retries=1,
        )
        payload = json.loads(raw.decode("utf-8"))
        datas = payload.get("Datas")
        if isinstance(datas, list) and datas:
            item = next(
                (d for d in datas if isinstance(d, dict) and str(d.get("FCODE") or "").strip() == code6),
                None,
            )
            if isinstance(item, dict):
                exp = payload.get("Expansion") if isinstance(payload.get("Expansion"), dict) else {}
                parsed = _parse_fund_mnf_item(item, exp)
                if parsed.get("iopv") is not None:
                    return parsed
    except Exception:
        pass
    # L2 fallback: Eastmoney official historical unit NAV (works globally incl. overseas CI runners)
    browser_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    try:
        lsjz_url = (
            f"https://api.fund.eastmoney.com/f10/lsjz"
            f"?fundCode={code6}&pageIndex=1&pageSize=1"
        )
        _, raw2 = _http_fetch(
            lsjz_url,
            headers={
                "User-Agent": browser_ua,
                "Referer": "https://fundf10.eastmoney.com/",
            },
            timeout=min(timeout, 8.0),
            retries=1,
        )
        p2 = json.loads(raw2.decode("utf-8"))
        rows2 = ((p2.get("Data") or {}).get("LSJZList")) if isinstance(p2, dict) else None
        if isinstance(rows2, list) and rows2 and isinstance(rows2[0], dict):
            dwjz = _clean_num(rows2[0].get("DWJZ"))
            fsrq = _norm_date(rows2[0].get("FSRQ"))
            if dwjz is not None and dwjz > 0:
                return {
                    "iopv": round(dwjz, 4),
                    "navDate": fsrq,
                    "navStatus": "T-1_NAV",
                }
    except Exception:
        pass
    # L3 fallback: Tencent global fund quote (qt.gtimg.cn/q=jj{code6}, works reliably from overseas CI)
    try:
        tx_url = f"https://qt.gtimg.cn/q=jj{code6}"
        _, raw3 = _http_fetch(
            tx_url,
            headers={"User-Agent": browser_ua, "Referer": "https://gu.qq.com/"},
            timeout=min(timeout, 8.0),
            retries=1,
        )
        txt3 = raw3.decode("gbk", errors="replace")
        m3 = re.search(rf'v_jj{re.escape(code6)}="([^"]+)"', txt3)
        if m3:
            parts3 = m3.group(1).split("~")
            if len(parts3) >= 9 and parts3[0].strip() == code6:
                nav3 = _clean_num(parts3[5])
                dt3 = _norm_date(parts3[8])
                if nav3 is not None and nav3 > 0:
                    return {
                        "iopv": round(nav3, 4),
                        "navDate": dt3,
                        "navStatus": "T-1_NAV",
                    }
    except Exception:
        pass
    return unavailable


# ==============================================================================
# Classification Helpers (assetType, sectorType, boardType, priceLimitPct, etfMeta)
# ==============================================================================


def _infer_asset_and_sector(
    spec_item: dict[str, Any],
    resolved: dict[str, Any],
    quote: dict[str, Any],
    q_meta: dict[str, Any],
    fund_bundle: dict[str, Any],
    org_type_hint: str | None,
    sec_meta: dict[str, Any],
    cn_etf_nav: dict[str, Any] | None = None,
) -> tuple[str, str, bool, bool, float | None, str | None, dict[str, Any] | None]:
    """Return (assetType, sectorType, isST, isADR, priceLimitPct, industry, etfMeta)."""
    market = resolved["market"]
    code = resolved["code"]
    name = str(q_meta.get("name") or spec_item.get("name") or resolved.get("name") or resolved["symbol"])
    industry = _clean_str(q_meta.get("industry")) or _clean_str(sec_meta.get("sicDescription"))
    sic = _clean_str(sec_meta.get("sic"))

    # 1. assetType
    explicit_asset = _clean_str(spec_item.get("assetType"))
    if explicit_asset in ("EQUITY", "ETF", "ADR", "REIT", "INDEX"):
        asset_type = explicit_asset
    else:
        asset_type = resolved["assetType"]
        if asset_type == "EQUITY":
            if market == "HK" and (q_meta.get("subType") == "GP-FUND" or "ETF" in name.upper() or "盈富基金" in name):
                asset_type = "ETF"
            elif market == "US" and (
                "ETF" in name.upper()
                or "ETF" in str(q_meta.get("enName") or "").upper()
                or (quote.get("peTtm") is None and quote.get("totalCap") is None and "信托" in name)
            ):
                asset_type = "ETF"
            elif market == "CN" and "ETF" in name.upper():
                asset_type = "ETF"
            elif sic == "6798" or "REIT" in name.upper() or "房托" in name:
                asset_type = "REIT"
            elif market == "US" and (
                code in KNOWN_US_ADRS
                or bool(q_meta.get("adrRatio"))
                or bool(sec_meta.get("isForeignIssuer"))
                or (fund_bundle.get("reportCurrency") not in (None, "USD"))
            ):
                asset_type = "ADR"

    is_adr = (asset_type == "ADR") or (
        market == "US" and (code in KNOWN_US_ADRS or bool(q_meta.get("adrRatio")) or bool(sec_meta.get("isForeignIssuer")))
    )

    # 2. sectorType
    explicit_sector = _clean_str(spec_item.get("sectorType"))
    if explicit_sector in ("NON_FINANCIAL", "BANK", "INSURANCE", "BROKER", "REIT"):
        sector_type = explicit_sector
    else:
        sector_type = "NON_FINANCIAL"
        ind_all = f"{industry or ''} {org_type_hint or ''} {name}"
        sic_num = int(sic) if (sic and sic.isdigit()) else None
        if asset_type == "REIT" or sic_num == 6798:
            sector_type = "REIT"
        elif (sic_num is not None and 6000 <= sic_num <= 6099) or "银行" in ind_all or "BANK" in ind_all.upper():
            sector_type = "BANK"
        elif (sic_num is not None and 6300 <= sic_num <= 6499) or "保险" in ind_all or "INSUR" in ind_all.upper():
            sector_type = "INSURANCE"
        elif (sic_num is not None and 6200 <= sic_num <= 6299) or any(w in ind_all for w in ("证券", "券商", "资本市场", "BROKER")):
            sector_type = "BROKER"

    # 3. isST & priceLimitPct
    is_st = bool(market == "CN" and asset_type == "EQUITY" and re.search(r"(^|\*)ST|退市", name.upper()))
    board_type = resolved["boardType"]
    if market == "CN" and asset_type != "INDEX":
        if board_type == "BSE":
            price_limit = 30.0
        elif board_type in ("GEM", "STAR"):
            price_limit = 20.0
        else:
            price_limit = 5.0 if is_st else 10.0
    else:
        price_limit = None

    # 4. etfMeta (populated ONLY for ETF)
    etf_meta: dict[str, Any] | None = None
    if asset_type == "ETF":
        tracking = (
            KNOWN_CN_ETF_TRACKING.get(code)
            or KNOWN_HK_ETFS.get(code)
            or KNOWN_US_ETFS.get(code)
        )
        if not tracking:
            if "300" in name:
                tracking = "沪深300"
            elif "恒生科技" in name:
                tracking = "恒生科技指数"
            elif "恒生" in name:
                tracking = "恒生指数"
            elif "标普500" in name or "S&P" in name.upper():
                tracking = "S&P 500"
            elif "纳斯达克" in name or "纳指" in name:
                tracking = "Nasdaq 100"
        iopv_val: float | None = None
        prem_pct: float | None = None
        nav_date: str | None = None
        nav_status = "UNAVAILABLE"
        if market == "CN" and isinstance(cn_etf_nav, dict):
            iopv_val = _clean_num(cn_etf_nav.get("iopv"))
            nav_date = _clean_str(cn_etf_nav.get("navDate"))
            raw_status = str(cn_etf_nav.get("navStatus") or "UNAVAILABLE")
            nav_status = raw_status if raw_status in ("REALTIME_IOPV", "T-1_NAV", "UNAVAILABLE") else "UNAVAILABLE"
            q_price = _clean_num(quote.get("price"))
            if iopv_val is not None and iopv_val > 0 and q_price is not None and q_price > 0:
                prem_pct = round((q_price / iopv_val - 1.0) * 100.0, 4)
            elif iopv_val is None or iopv_val <= 0:
                iopv_val = None
                nav_status = "UNAVAILABLE"

        etf_meta = {
            "aum": quote.get("totalCap"),
            "trackingIndex": tracking,
            "iopv": iopv_val,
            "premiumDiscountPct": prem_pct,
            "navDate": nav_date,
            "navStatus": nav_status,
            "expenseRatio": None,
            "dividendYieldTtm": None,
        }

    return asset_type, sector_type, is_st, is_adr, price_limit, industry, etf_meta


# ==============================================================================
# Public Entrypoints: fetch_quotes_only & fetch_all
# ==============================================================================


def _prepare_spec_and_benchmarks(
    symbols_spec: list[dict[str, Any]], settings: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve input symbols_spec and collect 5 default + any custom benchmarks."""
    row_specs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    bench_symbols: list[str] = list(DEFAULT_BENCHMARKS)

    # Extra benchmarks from settings if present
    for b_raw in (settings.get("benchmarks") or []):
        b_str = b_raw.get("symbol") if isinstance(b_raw, dict) else str(b_raw)
        b_res = _parse_canonical_syntax(b_str)
        if b_res.get("valid") and b_res["assetType"] == "INDEX" and b_res["symbol"] not in bench_symbols:
            bench_symbols.append(b_res["symbol"])

    seen_rows: set[str] = set()
    for item in symbols_spec or []:
        if not isinstance(item, dict):
            item = {"symbol": str(item)}
        raw_sym = str(item.get("symbol") or item.get("code") or item.get("inputCode") or "").strip()
        if not raw_sym:
            continue
        res = resolve_symbol(raw_sym, settings, allow_network=False)
        sym = res.get("symbol") or raw_sym
        if res.get("assetType") == "INDEX":
            if sym not in bench_symbols:
                bench_symbols.append(sym)
            continue
        if sym in seen_rows:
            continue
        seen_rows.add(sym)
        # Preserve explicit overrides from spec
        if item.get("assetType") in ("EQUITY", "ETF", "ADR", "REIT"):
            res["assetType"] = item["assetType"]
        row_specs.append((item, res))

    bench_resolved = [resolve_symbol(bs, settings, allow_network=False) for bs in bench_symbols]
    all_resolved = [r for _, r in row_specs] + bench_resolved
    return [i for i, _ in row_specs], [r for _, r in row_specs], bench_resolved


def fetch_quotes_only(
    symbols_spec: list[dict], settings: dict, allow_cache: bool = False
) -> dict:
    """Fast batch quote refresh (<1.5s for 50 symbols) for polling & enrich_quotes_fast."""
    t0 = time.monotonic()
    _ensure_cache_dirs()
    utc_now = dt.datetime.now(dt.timezone.utc)
    sessions = compute_market_sessions(utc_now)

    spec_items, row_resolved, bench_resolved = _prepare_spec_and_benchmarks(symbols_spec, settings)
    all_resolved = row_resolved + bench_resolved

    # Fetch quotes in batch
    quotes_map, q_meta_map, quote_src = _fetch_quotes_core(
        all_resolved, settings, sessions, allow_cache=allow_cache
    )

    # Fast FX rates from cached fx_history (zero network if cached today!)
    fx_hist = fetch_fx_history(settings, allow_cache=True)
    fx_rates = _derive_fx_rates_from_history(fx_hist, utc_now.date().isoformat())

    benchmarks_out: dict[str, Any] = {}
    for br in bench_resolved:
        bsym = br["symbol"]
        bq = quotes_map.get(bsym) or _empty_quote(br["currency"], (sessions.get(br["market"]) or {}).get("state", "CLOSED"), None)
        benchmarks_out[bsym] = {
            "symbol": bsym,
            "name": (q_meta_map.get(bsym) or {}).get("name") or br.get("name") or bsym,
            "market": br["market"],
            "currency": br["currency"],
            "quote": bq,
            "status": bq.get("status") or "error",
        }

    row_quotes = {r["symbol"]: quotes_map[r["symbol"]] for r in row_resolved if r.get("symbol") in quotes_map}
    ok_cnt = sum(1 for q in row_quotes.values() if q.get("status") == "ok")
    degraded = [s for s, q in row_quotes.items() if q.get("status") != "ok"]
    failed_tasks = [f"quote:{s}" for s in degraded]

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    local_now = (utc_now + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S+08:00")
    return {
        "schemaVersion": SCHEMA_VERSION,
        "meta": {
            "generatedAtUtc": utc_now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generatedAtLocal": local_now,
            "elapsedMs": elapsed_ms,
            "allowCache": bool(allow_cache),
            "sessions": sessions,
            "health": {
                "totalSymbols": len(row_resolved),
                "quoteOk": ok_cnt,
                "degradedSymbols": degraded,
                "failedTasks": failed_tasks,
            },
        },
        "fxRates": fx_rates,
        "benchmarks": benchmarks_out,
        "quotes": row_quotes,
        "sources": {
            "quote": quote_src,
            "fx": fx_rates.get("source") or "unknown",
        },
    }


def fetch_all(
    symbols_spec: list[dict],
    settings: dict,
    allow_cache: bool = True,
    include_fx_history: bool = True,
) -> dict:
    """Full three-market data acquisition producing the v2 Board contract payload."""
    t0 = time.monotonic()
    _ensure_cache_dirs()
    cfg = _get_data_cfg(settings)
    utc_now = dt.datetime.now(dt.timezone.utc)
    sessions = compute_market_sessions(utc_now)
    warnings: list[str] = []

    _, sec_cfg_req, sec_defaulted = _resolve_sec_ua_policy(settings)
    if sec_cfg_req:
        warnings.append("sec_user_agent_config_required")
    elif sec_defaulted:
        warnings.append("sec_user_agent_email_defaulted")

    spec_items, row_resolved, bench_resolved = _prepare_spec_and_benchmarks(symbols_spec, settings)
    all_resolved = row_resolved + bench_resolved

    # Step 1: Fetch FX history (or derive snapshot) + Batch Quotes concurrently!
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as top_ex:
        fx_fut = top_ex.submit(fetch_fx_history, settings, None, None, allow_cache)
        q_fut = top_ex.submit(_fetch_quotes_core, all_resolved, settings, sessions, allow_cache)
        fx_hist = fx_fut.result()
        quotes_map, q_meta_map, quote_src = q_fut.result()

    fx_rates = _derive_fx_rates_from_history(fx_hist, utc_now.date().isoformat())

    # Pre-warm SEC ticker map once if any non-ETF US symbols exist (unless placeholder guard skips SEC)
    has_us_corp = any(
        r.get("valid") and r["market"] == "US" and r["assetType"] not in ("ETF", "INDEX")
        for r in row_resolved
    )
    if has_us_corp and not sec_cfg_req:
        sec_map = _load_sec_tickers(settings, allow_network=True)
        for r in row_resolved:
            if r["market"] == "US" and r["assetType"] not in ("ETF", "INDEX") and not r.get("cik"):
                cik = sec_map.get(r["code"]) or sec_map.get(r["code"].replace(".", "-"))
                if cik:
                    r["cik"] = cik
                    _registry_update(r["symbol"], {"cik": cik})

    # Pre-warm HKEX full active stockId map once if any HK symbols exist (TTL 7 days)
    has_hk_sym = any(
        r.get("valid") and r["market"] == "HK" and r["assetType"] != "INDEX"
        for r in row_resolved
    )
    if has_hk_sym:
        hkex_map = _load_hkex_activestock_map(cfg["timeoutSec"], allow_network=True)
        for r in row_resolved:
            if r["market"] == "HK" and r["assetType"] != "INDEX":
                sid = hkex_map.get(r["code"])
                if sid:
                    _registry_update(r["symbol"], {"hkexStockId": sid})

    # Step 2: Parallel fetch of K-lines (rows + 5 benchmarks), Fundamentals, Announcements, CN ETF IOPV/NAV
    klines_out: dict[str, list[dict[str, Any]]] = {}
    kline_meta_map: dict[str, dict[str, Any]] = {}
    fund_map: dict[str, tuple[dict[str, Any], str | None]] = {}
    ann_map: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    cn_etf_nav_map: dict[str, dict[str, Any]] = {}

    spec_by_sym = {r["symbol"]: item for item, r in zip(spec_items, row_resolved) if r.get("symbol")}

    def _task_kline(r: dict[str, Any], yrs: int) -> tuple[str, dict[str, Any]]:
        sym = r["symbol"]
        q = quotes_map.get(sym)
        # Skip network fetch for clearly invalid symbol (no quote and no secid)
        if not r.get("valid") or (q and q.get("status") == "error" and r["market"] == "US" and not r.get("eastmoneySecid")):
            return sym, {
                "symbol": sym,
                "klineMeta": {
                    "source": "none",
                    "adjustMethod": "unadjusted" if r["assetType"] == "INDEX" else "qfq_geometric",
                    "count": 0,
                    "startDate": None,
                    "endDate": None,
                    "lastBarComplete": False,
                    "isShortHistory": True,
                    "qualityWarning": "quote_unavailable_symbol_invalid",
                    "status": "error",
                    "isStale": False,
                },
                "bars": [],
            }
        return sym, fetch_kline_single(sym, settings, years=yrs, allow_cache=allow_cache, anchor_quote=q)

    def _task_ann(r: dict[str, Any]) -> tuple[str, tuple[dict[str, Any], dict[str, Any]]]:
        sym = r["symbol"]
        q = quotes_map.get(sym)
        if not r.get("valid") or (q and q.get("status") == "error" and r["market"] == "US" and not r.get("eastmoneySecid")):
            return sym, ({"status": "unavailable", "source": "none", "items": []}, {})
        return sym, _fetch_announcements_for_symbol(r, settings, allow_cache)

    def _task_fund(r: dict[str, Any]) -> tuple[str, tuple[dict[str, Any], str | None]]:
        sym = r["symbol"]
        q = quotes_map.get(sym)
        if not r.get("valid") or (q and q.get("status") == "error" and r["market"] == "US" and not r.get("eastmoneySecid")):
            return sym, ({
                "status": "unavailable",
                "source": "none",
                "reason": "symbol_invalid",
                "accountingStandard": None,
                "reportCurrency": None,
                "currencyMismatchWithQuote": False,
                "latest": None,
                "history": [],
            }, None)
        sp = spec_by_sym.get(sym) or {}
        return sym, _fetch_fundamentals_for_symbol(
            r, q, fx_rates, settings, allow_cache, sector_hint=_clean_str(sp.get("sectorType"))
        )

    def _task_cn_etf_nav(r: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        sym = r["symbol"]
        return sym, _fetch_cn_etf_nav(r.get("code") or "", cfg["timeoutSec"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=cfg["maxWorkers"]) as pool:
        k_futs = []
        nav_futs = []
        for r in row_resolved:
            sym = r["symbol"]
            sp = spec_by_sym.get(sym) or {}
            is_dca = bool(sp.get("isDcaCandidate")) or r["assetType"] in ("ETF", "INDEX")
            yrs = cfg["dcaKlineYears"] if is_dca else cfg["klineYears"]
            k_futs.append(pool.submit(_task_kline, r, yrs))
            qm_name = str((q_meta_map.get(sym) or {}).get("name") or sp.get("name") or r.get("name") or "")
            is_cn_etf = (
                r.get("valid")
                and r["market"] == "CN"
                and (r["assetType"] == "ETF" or sp.get("assetType") == "ETF" or "ETF" in qm_name.upper())
            )
            if is_cn_etf:
                nav_futs.append(pool.submit(_task_cn_etf_nav, r))
        for br in bench_resolved:
            k_futs.append(pool.submit(_task_kline, br, cfg["dcaKlineYears"]))

        a_futs = [pool.submit(_task_ann, r) for r in row_resolved]
        f_futs = [pool.submit(_task_fund, r) for r in row_resolved]

        for fut in concurrent.futures.as_completed(k_futs):
            try:
                sym, res = fut.result()
                klines_out[sym] = res["bars"]
                kline_meta_map[sym] = res["klineMeta"]
            except Exception as exc:
                warnings.append(f"kline_task_error:{exc}")

        for fut in concurrent.futures.as_completed(a_futs):
            try:
                sym, res = fut.result()
                ann_map[sym] = res
            except Exception as exc:
                warnings.append(f"ann_task_error:{exc}")

        for fut in concurrent.futures.as_completed(f_futs):
            try:
                sym, res = fut.result()
                fund_map[sym] = res
            except Exception as exc:
                warnings.append(f"fund_task_error:{exc}")

        for fut in concurrent.futures.as_completed(nav_futs):
            try:
                sym, res = fut.result()
                cn_etf_nav_map[sym] = res
            except Exception as exc:
                warnings.append(f"etf_nav_task_error:{exc}")

    # Persist updated symbol registry (orgIds, hkexStockIds, CIKs, etc.)
    _save_registry()

    # Step 3: Assemble benchmarks
    benchmarks_out: dict[str, Any] = {}
    kline_sources: set[str] = set()
    for br in bench_resolved:
        bsym = br["symbol"]
        bq = quotes_map.get(bsym) or _empty_quote(br["currency"], (sessions.get(br["market"]) or {}).get("state", "CLOSED"), None)
        bkm = kline_meta_map.get(bsym) or {
            "source": "none", "adjustMethod": "unadjusted", "count": 0,
            "startDate": None, "endDate": None, "lastBarComplete": False,
            "isShortHistory": True, "qualityWarning": "missing", "status": "error", "isStale": False,
        }
        if bkm.get("source") and bkm["source"] != "none":
            kline_sources.add(bkm["source"])
        b_status = "ok" if (bq.get("status") == "ok" and bkm.get("status") == "ok") else (
            "degraded" if (bq.get("status") == "ok" or bkm.get("status") == "ok") else "error"
        )
        benchmarks_out[bsym] = {
            "symbol": bsym,
            "name": (q_meta_map.get(bsym) or {}).get("name") or br.get("name") or bsym,
            "market": br["market"],
            "currency": br["currency"],
            "quote": bq,
            "klineMeta": bkm,
            "status": b_status,
        }

    # Step 4: Assemble rows, groups, dca candidates, health
    rows_out: list[dict[str, Any]] = []
    groups_order: list[str] = []
    dca_candidates: list[str] = []
    fund_sources: set[str] = set()
    ann_sources: set[str] = set()
    degraded_symbols: list[str] = []
    failed_tasks: list[str] = []
    quote_ok_cnt = 0
    kline_ok_cnt = 0

    for sp, r in zip(spec_items, row_resolved):
        sym = r["symbol"]
        q = quotes_map.get(sym) or _empty_quote(r["currency"] or "USD", (sessions.get(r["market"] or "US") or {}).get("state", "CLOSED"), r.get("boardLot"))
        qm = q_meta_map.get(sym) or {}
        km = kline_meta_map.get(sym) or {
            "source": "none", "adjustMethod": "qfq_geometric", "count": 0,
            "startDate": None, "endDate": None, "lastBarComplete": False,
            "isShortHistory": True, "qualityWarning": "missing", "status": "error", "isStale": False,
        }
        fb, org_type_hint = fund_map.get(sym, ({
            "status": "unavailable", "source": None, "reason": "missing",
            "accountingStandard": None, "reportCurrency": None, "currencyMismatchWithQuote": False,
            "latest": None, "history": [],
        }, None))
        ab, sec_meta = ann_map.get(sym, ({"status": "unavailable", "source": None, "items": []}, {}))

        asset_type, sector_type, is_st, is_adr, price_limit, industry, etf_meta = _infer_asset_and_sector(
            sp, r, q, qm, fb, org_type_hint, sec_meta, cn_etf_nav=cn_etf_nav_map.get(sym)
        )

        # Ensure ETF quote clears PE/PB and fundamentals marked not_applicable if discovered dynamically
        if asset_type == "ETF":
            q["peTtm"] = None
            q["peType"] = None
            q["pb"] = None

        grp = _clean_str(sp.get("group")) or {
            "CN": "A股自选", "HK": "港股自选", "US": "美股自选"
        }.get(r["market"] or "US", "自选")
        if grp not in groups_order:
            groups_order.append(grp)

        bench_sym = _clean_str(sp.get("benchmarkSymbol")) or r.get("benchmarkSymbol") or {
            "CN": "IDX:SH000300", "HK": "IDX:HKHSI", "US": "IDX:USSPX"
        }.get(r["market"] or "US", "IDX:USSPX")

        name = _clean_str(sp.get("name")) or _clean_str(qm.get("name")) or _clean_str(r.get("name")) or sym
        tags = [str(t) for t in (sp.get("tags") or []) if str(t).strip()]

        if bool(sp.get("isDcaCandidate")) or asset_type == "ETF":
            if sym not in dca_candidates:
                dca_candidates.append(sym)

        if q.get("status") == "ok":
            quote_ok_cnt += 1
        else:
            failed_tasks.append(f"quote:{sym}")
        if km.get("status") == "ok":
            kline_ok_cnt += 1
        else:
            failed_tasks.append(f"kline:{sym}")
        if q.get("status") != "ok" or km.get("status") != "ok":
            degraded_symbols.append(sym)

        if km.get("source") and km["source"] != "none":
            kline_sources.add(km["source"])
        if fb.get("source"):
            fund_sources.add(fb["source"])
        if ab.get("source"):
            ann_sources.add(ab["source"])

        rows_out.append({
            "symbol": sym,
            "inputCode": r.get("inputCode"),
            "name": name,
            "group": grp,
            "market": r["market"] or "US",
            "exchange": r["exchange"] or "US",
            "assetType": asset_type,
            "sectorType": sector_type,
            "industry": industry,
            "boardType": r["boardType"] or "US_REGULAR",
            "isST": is_st,
            "isADR": is_adr,
            "priceLimitPct": price_limit,
            "currency": r["currency"] or "USD",
            "benchmarkSymbol": bench_sym,
            "portfolioOnly": bool(sp.get("portfolioOnly", False)),
            "tags": tags,
            "quote": q,
            "klineMeta": km,
            "etfMeta": etf_meta,
            "indicators": None,
            "chartSeedState": None,
            "fundamentalMetrics": None,
            "factorScore": None,
            "fundamentals": fb,
            "announcements": ab,
        })

    dca_default = None
    dca_cfg = settings.get("dcaDefaults") if isinstance(settings.get("dcaDefaults"), dict) else {}
    if dca_cfg.get("defaultSymbol") in dca_candidates:
        dca_default = dca_cfg["defaultSymbol"]
    elif dca_candidates:
        dca_default = dca_candidates[0]

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    local_now = (utc_now + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S+08:00")

    return {
        "schemaVersion": SCHEMA_VERSION,
        "meta": {
            "generatedAtUtc": utc_now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "generatedAtLocal": local_now,
            "elapsedMs": elapsed_ms,
            "allowCache": bool(allow_cache),
            "redacted": False,
            "klineWindowTruncated": False,
            "warnings": warnings,
            "sessions": sessions,
            "health": {
                "totalSymbols": len(rows_out),
                "quoteOk": quote_ok_cnt,
                "klineOk": kline_ok_cnt,
                "degradedSymbols": degraded_symbols,
                "failedTasks": failed_tasks,
            },
        },
        "fxRates": fx_rates,
        "fxHistory": fx_hist if include_fx_history else None,
        "groups": groups_order,
        "benchmarks": benchmarks_out,
        "rows": rows_out,
        "klines": klines_out,
        "dca": {
            "defaultSymbol": dca_default,
            "candidates": dca_candidates,
            "snapshots": {},
            "series": {},
        },
        "portfolio": None,
        "factors": None,
        "alerts": {
            "activeAlerts": [],
            "newlyTriggered": [],
            "recentHistory": [],
        },
        "calendarEvents": [],
        "sources": {
            "quote": quote_src,
            "kline": "+".join(sorted(kline_sources)) if kline_sources else "none",
            "fundamental": "+".join(sorted(fund_sources)) if fund_sources else "none",
            "announcement": "+".join(sorted(ann_sources)) if ann_sources else "none",
            "fx": fx_rates.get("source") or "none",
            "calendar": "phase2_pending",
        },
    }
