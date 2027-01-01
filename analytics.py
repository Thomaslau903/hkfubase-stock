"""
analytics.py — Agent B (SIMON) Quantitative Calculation & Factor Engine (v2.0)

Strict purity invariants:
- 100% Python 3.11+ standard library only (datetime, math, typing).
- ZERO network requests, ZERO disk reads/writes, ZERO mutation of caller inputs.
- Strict null hygiene: missing/undefined values are strictly None (JSON null);
  never NaN, Infinity, "", or "—".
- Aligned 100% with contracts/contracts_v2.md and the 4 machine-readable specs:
  indicator_contract_v2.json, factor_contract_v2.json,
  dca_algorithm_spec.json, alert_rule_spec.json.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import math
from typing import Any


SCHEMA_VERSION = "2.0"
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()

FACTOR_CLUSTERS: tuple[str, ...] = (
    "value",
    "quality",
    "growth",
    "momentum",
    "lowVol",
    "priceVol",
)

DEFAULT_FACTOR_WEIGHTS: dict[str, float] = {
    "value": 0.20,
    "quality": 0.20,
    "growth": 0.15,
    "momentum": 0.15,
    "lowVol": 0.15,
    "priceVol": 0.15,
}

DEFAULT_RISK_THRESHOLDS: dict[str, float] = {
    "singlePositionMaxPct": 25.0,
    "top3MaxPct": 60.0,
    "marketMaxPct": 70.0,
    "currencyMaxPct": 80.0,
    "hhiWarning": 2500.0,
    "maxDrawdownWarnPct": -20.0,
}

MIN_MARKET_SAMPLE_FOR_BACKTEST = 15

_BANK_INS_BROKER = frozenset({"BANK", "INSURANCE", "BROKER"})
_BANK_INS = frozenset({"BANK", "INSURANCE"})
_FIN_REIT = frozenset({"BANK", "INSURANCE", "BROKER", "REIT"})
_EXEMPT_ASSET_TYPES = frozenset({"ETF", "INDEX"})
_EQUITY_ASSET_TYPES = frozenset({"EQUITY", "ADR", "REIT"})

_TECHNICAL_ALERT_TYPES = frozenset({
    "macd_golden_cross",
    "macd_dead_cross",
    "kdj_golden_cross",
    "kdj_dead_cross",
    "price_cross_ma_up",
    "price_cross_ma_down",
    "boll_break_up",
    "boll_break_low",
    "divergence_bull",
    "divergence_bear",
    "mtf_resonance_change",
})

_EVENT_ALERT_TYPES = frozenset({
    "earnings_within_days",
    "new_financial_report",
    "announcement_keyword",
    "ex_dividend_soon",
})


# =============================================================================
# 1. Pure Numeric, Date & FX Utilities
# =============================================================================

def _clean_float(val: Any) -> float | None:
    """Convert to finite float or None (never bool/NaN/Inf)."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip()
        if not s or s in ("—", "-", "N/A", "null", "None", "NaN"):
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _safe_div(num: float | None, den: float | None, eps: float = 1e-15) -> float | None:
    if num is None or den is None:
        return None
    if abs(den) <= eps:
        return None
    res = num / den
    return res if math.isfinite(res) else None


def _rnd(val: float | None, digits: int = 4) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    r = round(val, digits)
    return 0.0 if r == 0.0 else r


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _round_half_up(x: float) -> int:
    """Matches JS Math.round(x) for non-negative x."""
    return int(math.floor(x + 0.5))


def epoch_day(date_str: str) -> int:
    """Convert 'YYYY-MM-DD' to UTC integer epoch day (1970-01-01 == 0)."""
    s = str(date_str).strip()[:10]
    y = int(s[0:4])
    m = int(s[5:7])
    d = int(s[8:10])
    return date(y, m, d).toordinal() - _EPOCH_ORDINAL


def _parse_utc_dt(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        try:
            d = date.fromisoformat(s[:10])
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        except ValueError:
            return None


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_currency(ccy: str | None) -> str | None:
    if not ccy or not isinstance(ccy, str):
        return None
    u = ccy.strip().upper()
    if u in ("RMB", "CNH", "CNY"):
        return "CNY"
    if u in ("HKD", "HK$"):
        return "HKD"
    if u in ("USD", "US$"):
        return "USD"
    return u if u else None


def _get_fx_rate(
    fx_rates: dict[str, Any] | None,
    from_ccy: str | None,
    to_ccy: str | None,
    use_prev: bool = False,
) -> float | None:
    """Resolve conversion multiplier: 1 unit of from_ccy -> X units of to_ccy."""
    f_ccy = _norm_currency(from_ccy)
    t_ccy = _norm_currency(to_ccy)
    if not f_ccy or not t_ccy:
        return None
    if f_ccy == t_ccy:
        return 1.0
    if not isinstance(fx_rates, dict):
        return None

    matrix_key = "prevMatrix" if use_prev else "matrix"
    mat = fx_rates.get(matrix_key)
    if isinstance(mat, dict):
        row = mat.get(f_ccy)
        if isinstance(row, dict):
            direct = _clean_float(row.get(t_ccy))
            if direct is not None and direct > 0.0:
                return direct
        inv_row = mat.get(t_ccy)
        if isinstance(inv_row, dict):
            inv = _clean_float(inv_row.get(f_ccy))
            if inv is not None and inv > 0.0:
                return 1.0 / inv
        usd_row = mat.get("USD")
        if isinstance(usd_row, dict):
            u_f = 1.0 if f_ccy == "USD" else _clean_float(usd_row.get(f_ccy))
            u_t = 1.0 if t_ccy == "USD" else _clean_float(usd_row.get(t_ccy))
            if u_f is not None and u_t is not None and u_f > 0.0 and u_t > 0.0:
                return u_t / u_f

    if not use_prev:
        rates = fx_rates.get("rates")
        if isinstance(rates, dict):
            base = _norm_currency(fx_rates.get("base")) or "USD"
            r_f = 1.0 if f_ccy == base else _clean_float(rates.get(f_ccy))
            r_t = 1.0 if t_ccy == base else _clean_float(rates.get(t_ccy))
            if r_f is not None and r_t is not None and r_f > 0.0 and r_t > 0.0:
                return r_t / r_f

    return None


def _median(vals: list[float]) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def _mean(vals: list[float]) -> float:
    return sum(vals) / len(vals)


def _std(vals: list[float], ddof: int = 0) -> float | None:
    n = len(vals)
    if n <= ddof:
        return None
    mu = sum(vals) / n
    var = sum((x - mu) ** 2 for x in vals) / (n - ddof)
    return math.sqrt(var) if var > 0.0 else 0.0


def _pct_rank_midpoint(values_by_key: dict[str, float]) -> dict[str, float]:
    """
    Midpoint percentile rank within group:
    - n == 1 -> 50.0
    - n > 1  -> (count_less + 0.5 * (count_equal - 1)) / (n - 1) * 100.0
    """
    n = len(values_by_key)
    if n == 0:
        return {}
    if n == 1:
        only_k = next(iter(values_by_key))
        return {only_k: 50.0}
    vals = list(values_by_key.values())
    out: dict[str, float] = {}
    denom = float(n - 1)
    for k, v in values_by_key.items():
        less = 0
        eq = 0
        for other in vals:
            if other < v:
                less += 1
            elif other == v:
                eq += 1
        out[k] = (less + 0.5 * (eq - 1)) / denom * 100.0
    return out


# =============================================================================
# 2. Chart 6 Indicators & Markov chartSeedState (Zero-Drift Spec)
# =============================================================================

def _extract_ohlcv(bars: list[dict[str, Any]]) -> tuple[
    list[str], list[float], list[float], list[float], list[float], list[float], list[float | None]
]:
    dates: list[str] = []
    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []
    amounts: list[float | None] = []

    for b in bars:
        if not isinstance(b, dict):
            continue
        c = _clean_float(b.get("close"))
        if c is None:
            continue
        o = _clean_float(b.get("open"))
        h = _clean_float(b.get("high"))
        lo = _clean_float(b.get("low"))
        v = _clean_float(b.get("volume"))
        a = _clean_float(b.get("amount"))
        d = str(b.get("date") or "")[:10]

        dates.append(d)
        opens.append(o if o is not None else c)
        highs.append(h if h is not None else c)
        lows.append(lo if lo is not None else c)
        closes.append(c)
        volumes.append(v if (v is not None and v >= 0.0) else 0.0)
        amounts.append(a if (a is not None and a >= 0.0) else None)

    return dates, opens, highs, lows, closes, volumes, amounts


def _rsi_from_rma(avg_gain: float, avg_loss: float) -> float:
    if avg_gain == 0.0 and avg_loss == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    if avg_gain == 0.0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def _calc_rsi_series_with_state(
    closes: list[float],
    period: int,
    seed_prev_close: float | None = None,
    seed_rma: list[float] | tuple[float, float] | None = None,
) -> tuple[list[float | None], list[tuple[float, float] | None]]:
    """
    Wilder RMA RSI(N).
    Returns (rsi_series, rma_state_series) where rma_state_series[t] = (avg_gain, avg_loss) | None.
    """
    n = len(closes)
    out: list[float | None] = [None] * n
    states: list[tuple[float, float] | None] = [None] * n
    if n == 0:
        return out, states

    use_seed = (
        seed_prev_close is not None
        and seed_rma is not None
        and len(seed_rma) == 2
        and _clean_float(seed_rma[0]) is not None
        and _clean_float(seed_rma[1]) is not None
    )

    if use_seed:
        avg_g = float(seed_rma[0])  # type: ignore[index]
        avg_l = float(seed_rma[1])  # type: ignore[index]
        prev_c = float(seed_prev_close)  # type: ignore[arg-type]
        inv_p = 1.0 / period
        pm1 = float(period - 1)
        for t in range(n):
            delta = closes[t] - prev_c
            gain = delta if delta > 0.0 else 0.0
            loss = -delta if delta < 0.0 else 0.0
            avg_g = (avg_g * pm1 + gain) * inv_p
            avg_l = (avg_l * pm1 + loss) * inv_p
            states[t] = (avg_g, avg_l)
            out[t] = _rsi_from_rma(avg_g, avg_l)
            prev_c = closes[t]
        return out, states

    if n <= period:
        return out, states

    sum_g = 0.0
    sum_l = 0.0
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        if delta > 0.0:
            sum_g += delta
        elif delta < 0.0:
            sum_l -= delta
    avg_g = sum_g / period
    avg_l = sum_l / period
    states[period] = (avg_g, avg_l)
    out[period] = _rsi_from_rma(avg_g, avg_l)

    inv_p = 1.0 / period
    pm1 = float(period - 1)
    for t in range(period + 1, n):
        delta = closes[t] - closes[t - 1]
        gain = delta if delta > 0.0 else 0.0
        loss = -delta if delta < 0.0 else 0.0
        avg_g = (avg_g * pm1 + gain) * inv_p
        avg_l = (avg_l * pm1 + loss) * inv_p
        states[t] = (avg_g, avg_l)
        out[t] = _rsi_from_rma(avg_g, avg_l)

    return out, states


def _calc_ema_series(
    values: list[float],
    period: int,
    seed_val: float | None = None,
) -> list[float]:
    n = len(values)
    if n == 0:
        return []
    alpha = 2.0 / (period + 1.0)
    one_m = 1.0 - alpha
    out = [0.0] * n
    if seed_val is not None:
        cur = alpha * values[0] + one_m * seed_val
    else:
        cur = values[0]
    out[0] = cur
    for t in range(1, n):
        cur = alpha * values[t] + one_m * cur
        out[t] = cur
    return out


def _calc_sma_series(
    closes: list[float],
    period: int,
    pre_closes: list[float] | None = None,
) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n == 0:
        return out
    pre = pre_closes if pre_closes else []
    ext = pre + closes
    offset = len(pre)
    inv_p = 1.0 / period
    for t in range(n):
        end = offset + t + 1
        if end >= period:
            out[t] = sum(ext[end - period : end]) * inv_p
    return out


def _calc_boll_series(
    closes: list[float],
    period: int = 20,
    k: float = 2.0,
    boll_profile: str = "population",
    pre_closes: list[float] | None = None,
) -> dict[str, list[float | None]]:
    n = len(closes)
    mid_arr: list[float | None] = [None] * n
    up_arr: list[float | None] = [None] * n
    low_arr: list[float | None] = [None] * n
    if n == 0:
        return {"mid": mid_arr, "up": up_arr, "low": low_arr}

    ddof = 1 if boll_profile == "sample" else 0
    denom = float(period - ddof)
    pre = pre_closes if pre_closes else []
    ext = pre + closes
    offset = len(pre)

    for t in range(n):
        end = offset + t + 1
        if end >= period:
            win = ext[end - period : end]
            mu = sum(win) / period
            var = sum((x - mu) ** 2 for x in win) / denom
            sd = math.sqrt(var) if var > 0.0 else 0.0
            mid_arr[t] = mu
            up_arr[t] = mu + k * sd
            low_arr[t] = mu - k * sd

    return {"mid": mid_arr, "up": up_arr, "low": low_arr}


def _calc_kdj_series(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    seed_kdj: dict[str, Any] | None = None,
    pre_highs: list[float] | None = None,
    pre_lows: list[float] | None = None,
) -> dict[str, list[float | None]]:
    n = len(closes)
    k_arr: list[float | None] = [None] * n
    d_arr: list[float | None] = [None] * n
    j_arr: list[float | None] = [None] * n
    if n == 0:
        return {"k": k_arr, "d": d_arr, "j": j_arr}

    p_h = pre_highs if pre_highs else []
    p_l = pre_lows if pre_lows else []
    ext_h = p_h + highs
    ext_l = p_l + lows
    offset = len(p_h)

    prev_k = 50.0
    prev_d = 50.0
    if isinstance(seed_kdj, dict):
        sk = _clean_float(seed_kdj.get("k"))
        sd = _clean_float(seed_kdj.get("d"))
        if sk is not None and sd is not None:
            prev_k = sk
            prev_d = sd

    w23 = 2.0 / 3.0
    w13 = 1.0 / 3.0

    for t in range(n):
        idx = offset + t
        w_start = max(0, idx - 8)
        hhv = max(ext_h[w_start : idx + 1])
        llv = min(ext_l[w_start : idx + 1])
        if hhv == llv:
            rsv = 50.0
        else:
            rsv = (closes[t] - llv) / (hhv - llv) * 100.0
        k_val = w23 * prev_k + w13 * rsv
        d_val = w23 * prev_d + w13 * k_val
        j_val = 3.0 * k_val - 2.0 * d_val
        k_arr[t] = k_val
        d_arr[t] = d_val
        j_arr[t] = j_val
        prev_k = k_val
        prev_d = d_val

    return {"k": k_arr, "d": d_arr, "j": j_arr}


def _read_seed_num_map(mapping: Any, key: int) -> Any:
    if not isinstance(mapping, dict):
        return None
    if str(key) in mapping:
        return mapping[str(key)]
    if key in mapping:
        return mapping[key]
    return None


def calc_chart_indicators_series(
    bars: list[dict[str, Any]],
    seed_state: dict[str, Any] | None = None,
    boll_profile: str = "population",
) -> dict[str, Any]:
    """
    Compute all 6 chart indicator series aligned with bars length.
    Zero-drift Markov recursion when seed_state is provided.
    """
    profile = "sample" if boll_profile == "sample" else "population"
    _, _, highs, lows, closes, _, _ = _extract_ohlcv(bars)
    n = len(closes)

    if n == 0:
        return {
            "sma5": [],
            "sma10": [],
            "sma20": [],
            "sma60": [],
            "ema12": [],
            "ema26": [],
            "boll": {"mid": [], "up": [], "low": []},
            "macd": {"dif": [], "dea": [], "hist": []},
            "kdj": {"k": [], "d": [], "j": []},
            "rsi": {"rsi6": [], "rsi12": [], "rsi14": [], "rsi24": []},
        }

    seed = seed_state if isinstance(seed_state, dict) else None
    pre_closes: list[float] = []
    pre_highs: list[float] = []
    pre_lows: list[float] = []
    seed_ema12: float | None = None
    seed_ema26: float | None = None
    seed_dea: float | None = None
    seed_kdj: dict[str, Any] | None = None
    seed_prev_close: float | None = None
    seed_rsi_rma: dict[str, Any] | None = None

    if seed is not None:
        rc19 = seed.get("recentCloses19")
        if isinstance(rc19, list):
            pre_closes = [x for x in (_clean_float(v) for v in rc19) if x is not None]
        rh8 = seed.get("recentHighs8")
        if not isinstance(rh8, list):
            rh8 = seed.get("kdjWindowHighs")
        rl8 = seed.get("recentLows8")
        if not isinstance(rl8, list):
            rl8 = seed.get("kdjWindowLows")
        if isinstance(rh8, list) and isinstance(rl8, list) and len(rh8) == len(rl8):
            ch = [_clean_float(v) for v in rh8]
            cl = [_clean_float(v) for v in rl8]
            if all(v is not None for v in ch) and all(v is not None for v in cl):
                pre_highs = [float(v) for v in ch]  # type: ignore[arg-type]
                pre_lows = [float(v) for v in cl]   # type: ignore[arg-type]

        ema_map = seed.get("ema")
        seed_ema12 = _clean_float(_read_seed_num_map(ema_map, 12))
        seed_ema26 = _clean_float(_read_seed_num_map(ema_map, 26))
        seed_dea = _clean_float(seed.get("macdDea"))
        if isinstance(seed.get("kdj"), dict):
            seed_kdj = seed["kdj"]
        seed_prev_close = _clean_float(seed.get("prevClose"))
        if isinstance(seed.get("rsiRma"), dict):
            seed_rsi_rma = seed["rsiRma"]

    sma5 = _calc_sma_series(closes, 5, pre_closes)
    sma10 = _calc_sma_series(closes, 10, pre_closes)
    sma20 = _calc_sma_series(closes, 20, pre_closes)
    sma60 = _calc_sma_series(closes, 60, pre_closes)

    ema12 = _calc_ema_series(closes, 12, seed_ema12)
    ema26 = _calc_ema_series(closes, 26, seed_ema26)

    dif = [ema12[t] - ema26[t] for t in range(n)]
    dea = _calc_ema_series(dif, 9, seed_dea)
    hist = [2.0 * (dif[t] - dea[t]) for t in range(n)]

    boll = _calc_boll_series(closes, 20, 2.0, profile, pre_closes)
    kdj = _calc_kdj_series(highs, lows, closes, seed_kdj, pre_highs, pre_lows)

    rsi_out: dict[str, list[float | None]] = {}
    for p in (6, 12, 14, 24):
        s_rma = _read_seed_num_map(seed_rsi_rma, p) if seed_rsi_rma is not None else None
        r_series, _ = _calc_rsi_series_with_state(closes, p, seed_prev_close, s_rma)
        rsi_out[f"rsi{p}"] = r_series

    return {
        "sma5": sma5,
        "sma10": sma10,
        "sma20": sma20,
        "sma60": sma60,
        "ema12": ema12,
        "ema26": ema26,
        "boll": boll,
        "macd": {"dif": dif, "dea": dea, "hist": hist},
        "kdj": kdj,
        "rsi": rsi_out,
    }


def extract_chart_seed_state(
    bars: list[dict[str, Any]],
    window_size: int = 250,
) -> dict[str, Any] | None:
    """
    Extract exact Markov chartSeedState at seed_idx = len(bars) - window_size - 1
    so that calc_chart_indicators_series(bars[-window_size:], seed_state) matches
    full-history recursion within < 1e-12.
    Returns None when len(bars) <= window_size (no truncation).
    """
    dates, _, highs, lows, closes, _, _ = _extract_ohlcv(bars)
    n = len(closes)
    if window_size <= 0 or n <= window_size:
        return None

    start_idx = n - window_size
    seed_idx = start_idx - 1

    ema12 = _calc_ema_series(closes, 12)
    ema26 = _calc_ema_series(closes, 26)
    dif = [ema12[t] - ema26[t] for t in range(n)]
    dea = _calc_ema_series(dif, 9)
    kdj = _calc_kdj_series(highs, lows, closes)

    rsi_rma: dict[str, list[float] | None] = {}
    for p in (6, 12, 14, 24):
        _, st = _calc_rsi_series_with_state(closes, p)
        pair = st[seed_idx]
        rsi_rma[str(p)] = [pair[0], pair[1]] if pair is not None else None

    h8_start = max(0, start_idx - 8)
    c19_start = max(0, start_idx - 19)

    return {
        "version": SCHEMA_VERSION,
        "windowSize": window_size,
        "fullBarCount": n,
        "seedBarIndex": seed_idx,
        "seedBarDate": dates[seed_idx],
        "windowStartDate": dates[start_idx],
        "prevClose": closes[seed_idx],
        "ema": {
            "12": ema12[seed_idx],
            "26": ema26[seed_idx],
        },
        "macdDea": dea[seed_idx],
        "kdj": {
            "k": kdj["k"][seed_idx],
            "d": kdj["d"][seed_idx],
        },
        "rsiRma": rsi_rma,
        "recentHighs8": highs[h8_start:start_idx],
        "recentLows8": lows[h8_start:start_idx],
        "recentCloses19": closes[c19_start:start_idx],
    }


# =============================================================================
# 3. Core 26 Technical Indicators (calc_indicators)
# =============================================================================

def _calc_atr_dmi(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 14,
) -> tuple[float | None, dict[str, Any]]:
    n = len(closes)
    empty_dmi: dict[str, Any] = {
        "plusDi": None,
        "minusDi": None,
        "adx14": None,
        "trendStrength": None,
    }
    if n <= period:
        return None, empty_dmi

    tr_list: list[float] = [0.0] * n
    pdm_list: list[float] = [0.0] * n
    mdm_list: list[float] = [0.0] * n

    for t in range(1, n):
        hl = highs[t] - lows[t]
        hc = abs(highs[t] - closes[t - 1])
        lc = abs(lows[t] - closes[t - 1])
        tr_list[t] = max(hl, hc, lc)

        up_move = highs[t] - highs[t - 1]
        dn_move = lows[t - 1] - lows[t]
        pdm_list[t] = up_move if (up_move > dn_move and up_move > 0.0) else 0.0
        mdm_list[t] = dn_move if (dn_move > up_move and dn_move > 0.0) else 0.0

    # Wilder RMA initialized at t = period using t = 1..period
    sm_tr = sum(tr_list[1 : period + 1]) / period
    sm_pdm = sum(pdm_list[1 : period + 1]) / period
    sm_mdm = sum(mdm_list[1 : period + 1]) / period

    dx_vals: list[float] = []

    def _di_dx(s_tr: float, s_p: float, s_m: float) -> tuple[float, float, float]:
        if s_tr <= 1e-15:
            return 0.0, 0.0, 0.0
        pdi = 100.0 * s_p / s_tr
        mdi = 100.0 * s_m / s_tr
        denom = pdi + mdi
        dx = (100.0 * abs(pdi - mdi) / denom) if denom > 1e-15 else 0.0
        return pdi, mdi, dx

    pdi, mdi, dx = _di_dx(sm_tr, sm_pdm, sm_mdm)
    dx_vals.append(dx)

    pm1 = float(period - 1)
    inv_p = 1.0 / period
    for t in range(period + 1, n):
        sm_tr = (sm_tr * pm1 + tr_list[t]) * inv_p
        sm_pdm = (sm_pdm * pm1 + pdm_list[t]) * inv_p
        sm_mdm = (sm_mdm * pm1 + mdm_list[t]) * inv_p
        pdi, mdi, dx = _di_dx(sm_tr, sm_pdm, sm_mdm)
        dx_vals.append(dx)

    adx: float | None = None
    if len(dx_vals) >= period:
        adx = sum(dx_vals[:period]) / period
        for val in dx_vals[period:]:
            adx = (adx * pm1 + val) * inv_p

    strength: str | None = None
    if adx is not None:
        if adx >= 25.0:
            strength = "STRONG"
        elif adx >= 20.0:
            strength = "MODERATE"
        else:
            strength = "WEAK"

    return sm_tr, {
        "plusDi": _rnd(pdi, 2),
        "minusDi": _rnd(mdi, 2),
        "adx14": _rnd(adx, 2),
        "trendStrength": strength,
    }


def _calc_mfi14(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    period: int = 14,
) -> float | None:
    n = len(closes)
    if n <= period:
        return None
    start = n - period
    pos_flow = 0.0
    neg_flow = 0.0
    for t in range(start, n):
        tp = (highs[t] + lows[t] + closes[t]) / 3.0
        prev_tp = (highs[t - 1] + lows[t - 1] + closes[t - 1]) / 3.0
        mf = tp * volumes[t]
        if tp > prev_tp:
            pos_flow += mf
        elif tp < prev_tp:
            neg_flow += mf
    if pos_flow == 0.0 and neg_flow == 0.0:
        return 50.0
    if neg_flow == 0.0:
        return 100.0
    if pos_flow == 0.0:
        return 0.0
    ratio = pos_flow / neg_flow
    return 100.0 - 100.0 / (1.0 + ratio)


def _calc_cmf20(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    period: int = 20,
) -> float | None:
    n = len(closes)
    if n < period:
        return None
    mfv_sum = 0.0
    vol_sum = 0.0
    for t in range(n - period, n):
        hl = highs[t] - lows[t]
        vol = volumes[t]
        vol_sum += vol
        if hl > 1e-15:
            mfm = ((closes[t] - lows[t]) - (highs[t] - closes[t])) / hl
            mfv_sum += mfm * vol
    if vol_sum <= 1e-15:
        return None
    return mfv_sum / vol_sum


def _detect_divergence(
    highs: list[float],
    lows: list[float],
    rsi14: list[float | None],
    macd_dif: list[float],
) -> dict[str, Any]:
    """Deterministic swing-pivot divergence check over recent 60 bars."""
    n = len(highs)
    none_res = {"bullish": False, "bearish": False, "type": "NONE", "basis": None}
    if n < 30:
        return none_res

    lookback = min(60, n)
    start = n - lookback

    # Local minima & maxima with 2-bar wings
    swing_lows: list[int] = []
    swing_highs: list[int] = []
    for i in range(start + 2, n - 2):
        lo = lows[i]
        if lo <= lows[i - 1] and lo <= lows[i - 2] and lo <= lows[i + 1] and lo <= lows[i + 2]:
            swing_lows.append(i)
        hi = highs[i]
        if hi >= highs[i - 1] and hi >= highs[i - 2] and hi >= highs[i + 1] and hi >= highs[i + 2]:
            swing_highs.append(i)

    # Also allow the latest 2 bars as candidate second pivot if extreme
    if n - 2 >= start + 2 and lows[n - 1] < min(lows[n - 4 : n - 1]):
        swing_lows.append(n - 1)
    if n - 2 >= start + 2 and highs[n - 1] > max(highs[n - 4 : n - 1]):
        swing_highs.append(n - 1)

    bullish = False
    bull_basis: str | None = None
    if len(swing_lows) >= 2:
        p2 = swing_lows[-1]
        if n - 1 - p2 <= 10:
            for p1 in reversed(swing_lows[:-1]):
                if 5 <= (p2 - p1) <= 45:
                    if lows[p2] < lows[p1] * 0.995:
                        r1, r2 = rsi14[p1], rsi14[p2]
                        if r1 is not None and r2 is not None and r2 > r1 + 1.5:
                            bullish = True
                            bull_basis = "RSI14"
                            break
                        if macd_dif[p2] > macd_dif[p1]:
                            bullish = True
                            bull_basis = "MACD"
                            break

    bearish = False
    bear_basis: str | None = None
    if len(swing_highs) >= 2:
        p2 = swing_highs[-1]
        if n - 1 - p2 <= 10:
            for p1 in reversed(swing_highs[:-1]):
                if 5 <= (p2 - p1) <= 45:
                    if highs[p2] > highs[p1] * 1.005:
                        r1, r2 = rsi14[p1], rsi14[p2]
                        if r1 is not None and r2 is not None and r2 < r1 - 1.5:
                            bearish = True
                            bear_basis = "RSI14"
                            break
                        if macd_dif[p2] < macd_dif[p1]:
                            bearish = True
                            bear_basis = "MACD"
                            break

    if bullish and not bearish:
        return {"bullish": True, "bearish": False, "type": "BULL", "basis": bull_basis}
    if bearish and not bullish:
        return {"bullish": False, "bearish": True, "type": "BEAR", "basis": bear_basis}
    if bullish and bearish:
        # Prefer the more recent pivot
        if swing_lows[-1] >= swing_highs[-1]:
            return {"bullish": True, "bearish": False, "type": "BULL", "basis": bull_basis}
        return {"bullish": False, "bearish": True, "type": "BEAR", "basis": bear_basis}
    return none_res


def _resample_weekly(
    dates: list[str],
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> list[dict[str, Any]]:
    weekly: list[dict[str, Any]] = []
    cur_key: tuple[int, int] | None = None
    cur_bar: dict[str, Any] | None = None

    for i in range(len(closes)):
        ds = dates[i]
        if len(ds) < 10:
            continue
        try:
            d_obj = date(int(ds[0:4]), int(ds[5:7]), int(ds[8:10]))
        except ValueError:
            continue
        iso = d_obj.isocalendar()
        wk_key = (iso[0], iso[1])
        if wk_key != cur_key:
            if cur_bar is not None:
                weekly.append(cur_bar)
            cur_key = wk_key
            cur_bar = {
                "date": ds,
                "open": opens[i],
                "high": highs[i],
                "low": lows[i],
                "close": closes[i],
                "volume": volumes[i],
            }
        else:
            assert cur_bar is not None
            cur_bar["date"] = ds
            if highs[i] > cur_bar["high"]:
                cur_bar["high"] = highs[i]
            if lows[i] < cur_bar["low"]:
                cur_bar["low"] = lows[i]
            cur_bar["close"] = closes[i]
            cur_bar["volume"] += volumes[i]

    if cur_bar is not None:
        weekly.append(cur_bar)
    return weekly


def _trend_dir(close: float | None, sma20: float | None, dif: float | None, dea: float | None) -> str:
    if close is None or sma20 is None or dif is None or dea is None:
        return "NEUTRAL"
    if close > sma20 and dif > dea:
        return "BULL"
    if close < sma20 and dif < dea:
        return "BEAR"
    return "NEUTRAL"


def _mtf_resonance_label(daily_trend: str, weekly_trend: str | None) -> str:
    if weekly_trend is None:
        return "NEUTRAL"
    if daily_trend == "BULL" and weekly_trend == "BULL":
        return "BULL_RESONANCE"
    if daily_trend == "BEAR" and weekly_trend == "BEAR":
        return "BEAR_RESONANCE"
    if (daily_trend == "BULL" and weekly_trend == "BEAR") or (
        daily_trend == "BEAR" and weekly_trend == "BULL"
    ):
        return "DIVERGENT"
    return "NEUTRAL"


def _calc_benchmark_metrics(
    dates: list[str],
    closes: list[float],
    benchmark_bars: list[dict[str, Any]] | None,
) -> dict[str, float | None]:
    empty = {
        "rs20": None,
        "rs60": None,
        "rs250": None,
        "beta60": None,
        "beta250": None,
        "corr60": None,
    }
    if not benchmark_bars or len(closes) < 21:
        return empty

    b_map: dict[str, float] = {}
    for b in benchmark_bars:
        if not isinstance(b, dict):
            continue
        ds = str(b.get("date") or "")[:10]
        c = _clean_float(b.get("close"))
        if ds and c is not None and c > 0.0:
            b_map[ds] = c

    aligned_s: list[float] = []
    aligned_b: list[float] = []
    for ds, sc in zip(dates, closes):
        bc = b_map.get(ds)
        if bc is not None and sc > 0.0:
            aligned_s.append(sc)
            aligned_b.append(bc)

    m = len(aligned_s)
    if m < 21:
        return empty

    def _rs(k: int) -> float | None:
        if m <= k:
            return None
        sr = (aligned_s[-1] / aligned_s[-1 - k] - 1.0) * 100.0
        br = (aligned_b[-1] / aligned_b[-1 - k] - 1.0) * 100.0
        return _rnd(sr - br, 2)

    s_rets = [aligned_s[i] / aligned_s[i - 1] - 1.0 for i in range(1, m)]
    b_rets = [aligned_b[i] / aligned_b[i - 1] - 1.0 for i in range(1, m)]

    def _beta_corr(window: int, min_pts: int) -> tuple[float | None, float | None]:
        if len(s_rets) < min_pts:
            return None, None
        sr = s_rets[-window:]
        br = b_rets[-window:]
        k = len(sr)
        ms = sum(sr) / k
        mb = sum(br) / k
        cov = sum((sr[i] - ms) * (br[i] - mb) for i in range(k))
        var_b = sum((br[i] - mb) ** 2 for i in range(k))
        var_s = sum((sr[i] - ms) ** 2 for i in range(k))
        beta = (cov / var_b) if var_b > 1e-15 else None
        corr = (cov / math.sqrt(var_s * var_b)) if (var_s > 1e-15 and var_b > 1e-15) else None
        return _rnd(beta, 3), _rnd(corr, 3)

    beta60, corr60 = _beta_corr(60, 20)
    beta250, _ = _beta_corr(250, 60)

    return {
        "rs20": _rs(20),
        "rs60": _rs(60),
        "rs250": _rs(250),
        "beta60": beta60,
        "beta250": beta250,
        "corr60": corr60,
    }


def _calc_intraday_vol_ratio(
    current_vol: float | None,
    vol_ma5_prev: float | None,
    session_meta: dict[str, Any] | None,
    last_bar_complete: bool = True,
) -> float | None:
    if current_vol is None or vol_ma5_prev is None or vol_ma5_prev <= 1e-12:
        return None
    if isinstance(session_meta, dict):
        state = str(session_meta.get("state") or "").upper()
        elapsed = _clean_float(session_meta.get("elapsedMinutes"))
        total = _clean_float(session_meta.get("totalSessionMinutes"))
        if (
            state in ("OPEN", "TRADING", "MORNING", "AFTERNOON", "LUNCH_BREAK", "BREAK")
            and elapsed is not None
            and total is not None
            and total > 0.0
            and 0.0 < elapsed < total
        ):
            eff_elapsed = max(elapsed, 5.0)
            frac = eff_elapsed / total
            projected = current_vol / frac
            return _rnd(projected / vol_ma5_prev, 3)
        if not last_bar_complete and elapsed is not None and total is not None and 0.0 < elapsed < total:
            eff_elapsed = max(elapsed, 5.0)
            return _rnd((current_vol / (eff_elapsed / total)) / vol_ma5_prev, 3)
    return _rnd(current_vol / vol_ma5_prev, 3)


def _calc_linreg_r2(closes: list[float], window: int = 20) -> float | None:
    """OLS linear regression R^2 over the most recent `window` closing prices. Returns 0.0 on zero variance."""
    if window < 2 or len(closes) < window:
        return None
    ys = closes[-window:]
    m = float(window)
    x_bar = 0.5 * (m - 1.0)
    y_bar = sum(ys) / m
    s_xx = 0.0
    s_yy = 0.0
    s_xy = 0.0
    for i, y in enumerate(ys):
        dx = float(i) - x_bar
        dy = y - y_bar
        s_xx += dx * dx
        s_yy += dy * dy
        s_xy += dx * dy
    if s_yy <= 1e-15 or s_xx <= 1e-15:
        return 0.0
    r2 = (s_xy * s_xy) / (s_xx * s_yy)
    return _clamp(r2, 0.0, 1.0)


def _build_tech_summary(ind: dict[str, Any]) -> dict[str, Any]:
    """4-dimensional transparent technical summary (Trend 35%, Momentum 25%, Volume 20%, Volatility 20%) + CHOPPY filter."""
    signals: list[dict[str, str]] = []

    # 1. Trend [-100, +100]
    trend_pts: list[float] = []
    ma_align = ind.get("maAlignment")
    if ma_align == "BULL":
        trend_pts.append(80.0)
        signals.append({"dim": "trend", "code": "MA_BULL_ALIGN", "direction": "BULL", "detail": "MA5>MA10>MA20>MA60 多头排列"})
    elif ma_align == "BEAR":
        trend_pts.append(-80.0)
        signals.append({"dim": "trend", "code": "MA_BEAR_ALIGN", "direction": "BEAR", "detail": "MA5<MA10<MA20<MA60 空头排列"})
    elif ma_align == "MIXED":
        trend_pts.append(0.0)

    bias20 = ind.get("bias20")
    if bias20 is not None:
        trend_pts.append(_clamp(bias20 * 8.0, -70.0, 70.0))

    macd = ind.get("macd") or {}
    m_sig = macd.get("signal")
    if m_sig == "GOLDEN_CROSS":
        trend_pts.append(90.0)
        signals.append({"dim": "trend", "code": "MACD_GOLDEN_CROSS", "direction": "BULL", "detail": "MACD 金叉"})
    elif m_sig == "DEAD_CROSS":
        trend_pts.append(-90.0)
        signals.append({"dim": "trend", "code": "MACD_DEAD_CROSS", "direction": "BEAR", "detail": "MACD 死叉"})
    elif m_sig == "BULL":
        trend_pts.append(45.0 if macd.get("zeroAxis") == "ABOVE" else 20.0)
    elif m_sig == "BEAR":
        trend_pts.append(-45.0 if macd.get("zeroAxis") == "BELOW" else -20.0)

    dmi = ind.get("dmi") or {}
    pdi, mdi, adx = dmi.get("plusDi"), dmi.get("minusDi"), dmi.get("adx14")
    if pdi is not None and mdi is not None and adx is not None:
        if adx >= 20.0:
            d_score = 65.0 if pdi > mdi else -65.0
            trend_pts.append(d_score)
            signals.append({
                "dim": "trend",
                "code": "ADX_TREND_BULL" if pdi > mdi else "ADX_TREND_BEAR",
                "direction": "BULL" if pdi > mdi else "BEAR",
                "detail": f"ADX={adx:.1f} (+DI {pdi:.1f} vs -DI {mdi:.1f})",
            })

    # CHOPPY market filter: ADX14 < 20 and 20-bar linear regression R^2 < 0.30
    r2_20 = _clean_float(ind.get("r2_20"))
    is_choppy = bool(adx is not None and r2_20 is not None and adx < 20.0 and r2_20 < 0.30)
    choppy_damping = 0.5 if is_choppy else 1.0
    choppy_note = "震荡市(ADX<20且R²<0.30)，趋势信号置信度折半" if is_choppy else None

    trend_score = _mean(trend_pts) if trend_pts else 0.0
    if is_choppy:
        trend_score *= choppy_damping
        signals.append({
            "dim": "trend",
            "code": "CHOPPY_REGIME",
            "direction": "NEUTRAL",
            "detail": choppy_note,
        })

    if is_choppy:
        regime: str | None = "CHOPPY"
    elif adx is not None and adx >= 25.0 and (r2_20 is None or r2_20 >= 0.30):
        regime = "TRENDING"
    elif adx is not None:
        regime = "TRANSITION"
    else:
        regime = None
    trend_regime = dmi.get("trendStrength")

    # 2. Momentum [-100, +100]
    mom_pts: list[float] = []
    rsi14 = ind.get("rsi14")
    if rsi14 is not None:
        if rsi14 >= 75.0:
            mom_pts.append(-30.0)
            signals.append({"dim": "momentum", "code": "RSI14_OVERBOUGHT", "direction": "BEAR", "detail": f"RSI14={rsi14:.1f} 超买区"})
        elif rsi14 <= 25.0:
            mom_pts.append(35.0)
            signals.append({"dim": "momentum", "code": "RSI14_OVERSOLD", "direction": "BULL", "detail": f"RSI14={rsi14:.1f} 超卖区"})
        else:
            mom_pts.append(_clamp((rsi14 - 50.0) * 2.5, -60.0, 60.0))

    kdj = ind.get("kdj") or {}
    k_sig = kdj.get("signal")
    if k_sig == "GOLDEN_CROSS":
        mom_pts.append(75.0)
        signals.append({"dim": "momentum", "code": "KDJ_GOLDEN_CROSS", "direction": "BULL", "detail": "KDJ 金叉"})
    elif k_sig == "DEAD_CROSS":
        mom_pts.append(-75.0)
        signals.append({"dim": "momentum", "code": "KDJ_DEAD_CROSS", "direction": "BEAR", "detail": "KDJ 死叉"})
    elif kdj.get("j") is not None:
        jv = float(kdj["j"])
        if jv >= 100.0:
            mom_pts.append(-35.0)
        elif jv <= 0.0:
            mom_pts.append(35.0)
        else:
            mom_pts.append(_clamp((jv - 50.0) * 1.0, -45.0, 45.0))

    ret20 = ind.get("ret20d")
    if ret20 is not None:
        mom_pts.append(_clamp(ret20 * 4.0, -70.0, 70.0))

    div = ind.get("divergence") or {}
    if div.get("bullish"):
        mom_pts.append(70.0)
        signals.append({"dim": "momentum", "code": "BULL_DIVERGENCE", "direction": "BULL", "detail": f"底背离({div.get('basis')})"})
    elif div.get("bearish"):
        mom_pts.append(-70.0)
        signals.append({"dim": "momentum", "code": "BEAR_DIVERGENCE", "direction": "BEAR", "detail": f"顶背离({div.get('basis')})"})

    mom_score = _mean(mom_pts) if mom_pts else 0.0

    # 3. Volume [-100, +100]
    vol_pts: list[float] = []
    if ind.get("obvTrend") == "UP":
        vol_pts.append(45.0)
    elif ind.get("obvTrend") == "DOWN":
        vol_pts.append(-45.0)

    cmf20 = ind.get("cmf20")
    if cmf20 is not None:
        vol_pts.append(_clamp(cmf20 * 300.0, -80.0, 80.0))
        if cmf20 >= 0.15:
            signals.append({"dim": "volume", "code": "CMF_INFLOW", "direction": "BULL", "detail": f"CMF20={cmf20:.2f} 资金流入"})
        elif cmf20 <= -0.15:
            signals.append({"dim": "volume", "code": "CMF_OUTFLOW", "direction": "BEAR", "detail": f"CMF20={cmf20:.2f} 资金流出"})

    vwap_bias = ind.get("vwapBiasPct")
    if vwap_bias is not None:
        vol_pts.append(_clamp(vwap_bias * 10.0, -60.0, 60.0))

    mfi14 = ind.get("mfi14")
    if mfi14 is not None:
        vol_pts.append(_clamp((mfi14 - 50.0) * 1.8, -60.0, 60.0))

    vol_score = _mean(vol_pts) if vol_pts else 0.0

    # 4. Volatility & Structure [-100, +100]
    vola_pts: list[float] = []
    boll = ind.get("boll") or {}
    pct_b = boll.get("pctB")
    if pct_b is not None:
        if pct_b > 1.0:
            vola_pts.append(-20.0)
            signals.append({"dim": "volatility", "code": "BOLL_BREAK_UP", "direction": "BULL", "detail": "突破布林上轨"})
        elif pct_b < 0.0:
            vola_pts.append(25.0)
            signals.append({"dim": "volatility", "code": "BOLL_BREAK_LOW", "direction": "BEAR", "detail": "跌破布林下轨"})
        else:
            vola_pts.append(_clamp((pct_b - 0.5) * 80.0, -40.0, 40.0))

    mtf = ind.get("mtfResonance")
    if mtf == "BULL_RESONANCE":
        vola_pts.append(75.0)
        signals.append({"dim": "volatility", "code": "MTF_BULL_RESONANCE", "direction": "BULL", "detail": "日周多头共振"})
    elif mtf == "BEAR_RESONANCE":
        vola_pts.append(-75.0)
        signals.append({"dim": "volatility", "code": "MTF_BEAR_RESONANCE", "direction": "BEAR", "detail": "日周空头共振"})

    pos52 = ind.get("pos52wPct")
    if pos52 is not None:
        vola_pts.append(_clamp((pos52 - 50.0) * 0.8, -40.0, 40.0))

    vola_score = _mean(vola_pts) if vola_pts else 0.0

    weighted_signed = (
        0.35 * trend_score
        + 0.25 * mom_score
        + 0.20 * vol_score
        + 0.20 * vola_score
    )
    score_100 = _clamp(50.0 + weighted_signed * 0.5, 0.0, 100.0)

    if score_100 >= 75.0:
        rating = "STRONG_BUY"
        label = "强烈看多"
    elif score_100 >= 60.0:
        rating = "BUY"
        label = "偏多"
    elif score_100 >= 40.0:
        rating = "NEUTRAL"
        label = "中性"
    elif score_100 >= 25.0:
        rating = "SELL"
        label = "偏空"
    else:
        rating = "STRONG_SELL"
        label = "强烈看空"

    return {
        "score": _rnd(score_100, 1),
        "rating": rating,
        "label": label,
        "isChoppy": is_choppy,
        "r2_20": _rnd(r2_20, 4),
        "choppyDamping": choppy_damping,
        "regime": regime,
        "trendRegime": trend_regime,
        "choppyNote": choppy_note,
        "dimensions": {
            "trend": {"score": _rnd(50.0 + trend_score * 0.5, 1), "signed": _rnd(trend_score, 1), "weight": 0.35},
            "momentum": {"score": _rnd(50.0 + mom_score * 0.5, 1), "signed": _rnd(mom_score, 1), "weight": 0.25},
            "volume": {"score": _rnd(50.0 + vol_score * 0.5, 1), "signed": _rnd(vol_score, 1), "weight": 0.20},
            "volatility": {"score": _rnd(50.0 + vola_score * 0.5, 1), "signed": _rnd(vola_score, 1), "weight": 0.20},
        },
        "signals": signals,
    }


def calc_indicators(
    bars: list[dict[str, Any]],
    boll_profile: str = "population",
    benchmark_bars: list[dict[str, Any]] | None = None,
    session_meta: dict[str, Any] | None = None,
    adjust_method: str = "qfq_geometric",
    compute_profile: str = "phase1_core",
) -> dict[str, Any]:
    """
    Calculate all 26 Core Technical Indicators from daily OHLCV bars.
    Pure function; strict null hygiene.
    """
    profile = "sample" if boll_profile == "sample" else "population"
    dates, opens, highs, lows, closes, volumes, amounts = _extract_ohlcv(bars)
    n = len(closes)

    if n == 0:
        return {
            "computeProfile": compute_profile,
            "barCount": 0,
            "asOfDate": None,
            "bollProfile": profile,
            "adjustMethod": adjust_method,
            "sma5": None, "sma10": None, "sma20": None, "sma60": None, "sma120": None, "sma250": None,
            "ema12": None, "ema26": None, "ema50": None, "ema200": None,
            "maAlignment": None, "ma20SlopePct": None,
            "maCrosses": {"5": None, "10": None, "20": None, "60": None, "250": None},
            "bias5": None, "bias20": None, "bias60": None, "bias250": None,
            "macd": {"dif": None, "dea": None, "hist": None, "prevDif": None, "prevDea": None, "prevHist": None, "signal": None, "zeroAxis": None, "histExpanding": None},
            "rsi6": None, "rsi12": None, "rsi14": None, "rsi24": None, "prevRsi14": None, "rsiZone": None,
            "rsi": {"rsi6": None, "rsi12": None, "rsi14": None, "rsi24": None, "prevRsi14": None, "zone": None},
            "kdj": {"k": None, "d": None, "j": None, "prevK": None, "prevD": None, "prevJ": None, "signal": None},
            "boll": {"profile": profile, "mid": None, "up": None, "low": None, "bandwidthPct": None, "pctB": None, "position": None, "breakSignal": None},
            "atr14": None, "atrPct": None,
            "dmi": {"plusDi": None, "minusDi": None, "adx14": None, "trendStrength": None},
            "r2_20": None,
            "obv": None, "obvMa20": None, "obvSlope20Pct": None, "obvTrend": None,
            "vwap20": None, "vwapBiasPct": None, "vwapMethod": None,
            "volMa5": None, "volMa5Prev": None, "volMa20": None, "volRatio5": None, "intradayVolRatio": None,
            "mfi14": None, "cmf20": None,
            "ret1d": None, "ret5d": None, "ret10d": None, "ret20d": None, "ret60d": None, "ret120d": None, "ret250d": None, "ret12mEx1m": None, "ytdRet": None,
            "hv20": None, "hv60": None, "hv250": None, "downsideVol60": None,
            "high52w": None, "low52w": None, "pos52wPct": None, "ddFrom52wHighPct": None,
            "range52w": {"high52w": None, "low52w": None, "pos52wPct": None, "ddFrom52wHighPct": None},
            "maxDd250Pct": None, "amplitudePct": None,
            "rs20": None, "rs60": None, "rs250": None, "beta60": None, "beta250": None, "corr60": None,
            "sharpe250": None,
            "pivots": {"pivot": None, "r1": None, "r2": None, "s1": None, "s2": None, "support20": None, "resistance20": None},
            "divergence": {"bullish": False, "bearish": False, "type": "NONE", "basis": None},
            "weekly": None, "mtfResonance": "NEUTRAL", "prevMtfResonance": "NEUTRAL",
            "techSummary": {
                "score": None,
                "rating": None,
                "label": None,
                "isChoppy": False,
                "r2_20": None,
                "choppyDamping": 1.0,
                "regime": None,
                "trendRegime": None,
                "choppyNote": None,
                "dimensions": {},
                "signals": [],
            },
            "live": {},
        }

    # Core chart series (exact shared math)
    chart_s = calc_chart_indicators_series(bars, seed_state=None, boll_profile=profile)
    sma5_s = chart_s["sma5"]
    sma10_s = chart_s["sma10"]
    sma20_s = chart_s["sma20"]
    sma60_s = chart_s["sma60"]
    sma120_s = _calc_sma_series(closes, 120)
    sma250_s = _calc_sma_series(closes, 250)

    ema12_s = chart_s["ema12"]
    ema26_s = chart_s["ema26"]
    ema50_s = _calc_ema_series(closes, 50)
    ema200_s = _calc_ema_series(closes, 200)

    last_c = closes[-1]
    prev_c = closes[-2] if n >= 2 else None

    sma5 = sma5_s[-1]
    sma10 = sma10_s[-1]
    sma20 = sma20_s[-1]
    sma60 = sma60_s[-1]
    sma120 = sma120_s[-1]
    sma250 = sma250_s[-1]

    # MA Alignment
    ma_align: str | None = None
    if sma5 is not None and sma10 is not None and sma20 is not None and sma60 is not None:
        if sma5 > sma10 > sma20 > sma60:
            ma_align = "BULL"
        elif sma5 < sma10 < sma20 < sma60:
            ma_align = "BEAR"
        else:
            ma_align = "MIXED"

    ma20_slope: float | None = None
    if n >= 6 and sma20 is not None and sma20_s[-6] is not None and sma20_s[-6] > 0.0:
        ma20_slope = (sma20 / sma20_s[-6] - 1.0) * 100.0

    # MA Crosses
    ma_crosses: dict[str, str | None] = {}
    for p_str, arr in (("5", sma5_s), ("10", sma10_s), ("20", sma20_s), ("60", sma60_s), ("250", sma250_s)):
        if n >= 2 and arr[-1] is not None and arr[-2] is not None and prev_c is not None:
            if prev_c <= arr[-2] and last_c > arr[-1]:
                ma_crosses[p_str] = "UP"
            elif prev_c >= arr[-2] and last_c < arr[-1]:
                ma_crosses[p_str] = "DOWN"
            else:
                ma_crosses[p_str] = None
        else:
            ma_crosses[p_str] = None

    def _bias(ma_val: float | None) -> float | None:
        if ma_val is None or ma_val <= 1e-12:
            return None
        return _rnd((last_c / ma_val - 1.0) * 100.0, 2)

    bias5 = _bias(sma5)
    bias20 = _bias(sma20)
    bias60 = _bias(sma60)
    bias250 = _bias(sma250)

    # MACD
    dif_s = chart_s["macd"]["dif"]
    dea_s = chart_s["macd"]["dea"]
    hist_s = chart_s["macd"]["hist"]
    dif, dea, hist = dif_s[-1], dea_s[-1], hist_s[-1]
    p_dif = dif_s[-2] if n >= 2 else None
    p_dea = dea_s[-2] if n >= 2 else None
    p_hist = hist_s[-2] if n >= 2 else None

    macd_sig: str | None = None
    if p_dif is not None and p_dea is not None:
        if p_dif <= p_dea and dif > dea:
            macd_sig = "GOLDEN_CROSS"
        elif p_dif >= p_dea and dif < dea:
            macd_sig = "DEAD_CROSS"
        elif dif > dea:
            macd_sig = "BULL"
        elif dif < dea:
            macd_sig = "BEAR"
    macd_zero = "ABOVE" if dif > 0 else ("BELOW" if dif < 0 else "AT")
    hist_exp = (abs(hist) > abs(p_hist)) if p_hist is not None else None

    # RSI
    rsi6_s = chart_s["rsi"]["rsi6"]
    rsi12_s = chart_s["rsi"]["rsi12"]
    rsi14_s = chart_s["rsi"]["rsi14"]
    rsi24_s = chart_s["rsi"]["rsi24"]
    rsi6 = rsi6_s[-1]
    rsi12 = rsi12_s[-1]
    rsi14 = rsi14_s[-1]
    rsi24 = rsi24_s[-1]
    prev_rsi14 = rsi14_s[-2] if n >= 2 else None
    rsi_zone: str | None = None
    if rsi14 is not None:
        rsi_zone = "OVERBOUGHT" if rsi14 >= 70.0 else ("OVERSOLD" if rsi14 <= 30.0 else "NEUTRAL")

    # KDJ
    k_s, d_s, j_s = chart_s["kdj"]["k"], chart_s["kdj"]["d"], chart_s["kdj"]["j"]
    kv, dv, jv = k_s[-1], d_s[-1], j_s[-1]
    pkv = k_s[-2] if n >= 2 else None
    pdv = d_s[-2] if n >= 2 else None
    pjv = j_s[-2] if n >= 2 else None
    kdj_sig: str | None = None
    if kv is not None and dv is not None:
        if pkv is not None and pdv is not None and pkv <= pdv and kv > dv:
            kdj_sig = "GOLDEN_CROSS"
        elif pkv is not None and pdv is not None and pkv >= pdv and kv < dv:
            kdj_sig = "DEAD_CROSS"
        elif jv is not None and jv >= 100.0:
            kdj_sig = "OVERBOUGHT"
        elif jv is not None and jv <= 0.0:
            kdj_sig = "OVERSOLD"
        else:
            kdj_sig = "NEUTRAL"

    # BOLL
    b_mid = chart_s["boll"]["mid"][-1]
    b_up = chart_s["boll"]["up"][-1]
    b_low = chart_s["boll"]["low"][-1]
    b_bw: float | None = None
    b_pctb: float | None = None
    b_pos: str | None = None
    b_break: str | None = None
    if b_mid is not None and b_up is not None and b_low is not None:
        if b_mid > 1e-12:
            b_bw = (b_up - b_low) / b_mid * 100.0
        span = b_up - b_low
        if span > 1e-12:
            b_pctb = (last_c - b_low) / span
        if last_c > b_up:
            b_pos = "ABOVE_UP"
            b_break = "BREAK_UP"
        elif last_c < b_low:
            b_pos = "BELOW_LOW"
            b_break = "BREAK_LOW"
        elif last_c >= b_mid:
            b_pos = "UPPER_HALF"
        else:
            b_pos = "LOWER_HALF"

    # ATR & DMI/ADX (Wilder RMA) + 20-bar OLS R^2 for CHOPPY filter
    atr14, dmi_obj = _calc_atr_dmi(highs, lows, closes, 14)
    r2_20 = _calc_linreg_r2(closes, 20)
    atr_pct = _safe_div(atr14, last_c)
    if atr_pct is not None:
        atr_pct *= 100.0

    # OBV
    obv_series = [0.0] * n
    obv_series[0] = volumes[0]
    for t in range(1, n):
        if closes[t] > closes[t - 1]:
            obv_series[t] = obv_series[t - 1] + volumes[t]
        elif closes[t] < closes[t - 1]:
            obv_series[t] = obv_series[t - 1] - volumes[t]
        else:
            obv_series[t] = obv_series[t - 1]
    obv_last = obv_series[-1]
    obv_ma20 = (sum(obv_series[-20:]) / 20.0) if n >= 20 else None
    obv_trend: str | None = None
    if obv_ma20 is not None:
        obv_trend = "UP" if obv_last > obv_ma20 else ("DOWN" if obv_last < obv_ma20 else "FLAT")
    obv_slope20: float | None = None
    if n >= 21:
        vol_avg20 = sum(volumes[-20:]) / 20.0
        if vol_avg20 > 1e-12:
            # Normalized 20-day OBV change in units of average daily volume (%)
            obv_slope20 = (obv_series[-1] - obv_series[-21]) / (20.0 * vol_avg20) * 100.0

    # VWAP20 (Adjustment-space consistent!)
    vwap20: float | None = None
    vwap_method: str | None = None
    if n >= 20:
        w_vol = sum(volumes[-20:])
        if w_vol > 1e-12:
            if adjust_method == "unadjusted" and all(a is not None and a > 0.0 for a in amounts[-20:]):
                vwap20 = sum(float(a) for a in amounts[-20:]) / w_vol  # type: ignore[arg-type]
                vwap_method = "amount_over_volume"
            else:
                tp_vol = sum(((highs[i] + lows[i] + closes[i]) / 3.0) * volumes[i] for i in range(n - 20, n))
                vwap20 = tp_vol / w_vol
                vwap_method = "typical_price_adjusted"
    vwap_bias = _rnd((last_c / vwap20 - 1.0) * 100.0, 2) if (vwap20 is not None and vwap20 > 1e-12) else None

    # Volume MA & Ratio
    vol_ma5 = (sum(volumes[-5:]) / 5.0) if n >= 5 else None
    vol_ma5_prev = (sum(volumes[-6:-1]) / 5.0) if n >= 6 else (vol_ma5 if n >= 5 else None)
    vol_ma20 = (sum(volumes[-20:]) / 20.0) if n >= 20 else None
    vol_ratio5 = _rnd(volumes[-1] / vol_ma5_prev, 3) if (vol_ma5_prev is not None and vol_ma5_prev > 1e-12) else None
    intraday_vr = _calc_intraday_vol_ratio(volumes[-1], vol_ma5_prev, session_meta, last_bar_complete=True)

    # MFI14 & CMF20
    mfi14 = _calc_mfi14(highs, lows, closes, volumes, 14)
    cmf20 = _calc_cmf20(highs, lows, closes, volumes, 20)

    # Multi-horizon Returns
    def _ret(k: int) -> float | None:
        if n <= k or closes[-1 - k] <= 1e-12:
            return None
        return _rnd((last_c / closes[-1 - k] - 1.0) * 100.0, 2)

    ret12m_ex1m: float | None = None
    if n >= 252 and closes[-252] > 1e-12:
        ret12m_ex1m = _rnd((closes[-22] / closes[-252] - 1.0) * 100.0, 2)
    elif n >= 250 and closes[-250] > 1e-12:
        ret12m_ex1m = _rnd((closes[-21] / closes[-250] - 1.0) * 100.0, 2)

    ytd_ret: float | None = None
    cur_yr = dates[-1][:4] if len(dates[-1]) >= 4 else ""
    if cur_yr:
        prev_yr_close: float | None = None
        for i in range(n - 1, -1, -1):
            if len(dates[i]) >= 4 and dates[i][:4] < cur_yr:
                prev_yr_close = closes[i]
                break
        if prev_yr_close is not None and prev_yr_close > 1e-12:
            ytd_ret = _rnd((last_c / prev_yr_close - 1.0) * 100.0, 2)

    # Volatility, Downside Vol, Sharpe250
    log_rets: list[float] = []
    simple_rets: list[float] = []
    for i in range(1, n):
        if closes[i - 1] > 1e-12 and closes[i] > 1e-12:
            log_rets.append(math.log(closes[i] / closes[i - 1]))
            simple_rets.append(closes[i] / closes[i - 1] - 1.0)

    sqrt252 = math.sqrt(252.0)

    def _hv(win: int) -> float | None:
        if len(log_rets) < win:
            return None
        sd = _std(log_rets[-win:], ddof=1)
        return _rnd(sd * sqrt252 * 100.0, 2) if sd is not None else None

    hv20 = _hv(20)
    hv60 = _hv(60)
    hv250 = _hv(250)

    downside_vol60: float | None = None
    if len(simple_rets) >= 60:
        r60 = simple_rets[-60:]
        ds_sq = sum((min(r, 0.0)) ** 2 for r in r60) / 60.0
        downside_vol60 = _rnd(math.sqrt(ds_sq) * sqrt252 * 100.0, 2)

    sharpe250: float | None = None
    if len(simple_rets) >= 60:
        r_win = simple_rets[-250:] if len(simple_rets) >= 250 else simple_rets
        sd_r = _std(r_win, ddof=1)
        if sd_r is not None and sd_r > 1e-12:
            ann_ret = _mean(r_win) * 252.0
            ann_vol = sd_r * sqrt252
            sharpe250 = _rnd((ann_ret - 0.02) / ann_vol, 3)

    # 52W Range & MaxDD250
    w52 = min(252, n)
    high52w = max(highs[-w52:])
    low52w = min(lows[-w52:])
    pos52w: float | None = None
    if high52w > low52w:
        pos52w = _rnd((last_c - low52w) / (high52w - low52w) * 100.0, 2)
    dd52w = _rnd((last_c / high52w - 1.0) * 100.0, 2) if high52w > 1e-12 else None

    c_win250 = closes[-min(250, n):]
    peak = c_win250[0]
    max_dd = 0.0
    for c in c_win250:
        if c > peak:
            peak = c
        if peak > 1e-12:
            dd = (c / peak - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd

    amp_pct = _rnd((highs[-1] - lows[-1]) / prev_c * 100.0, 2) if (prev_c is not None and prev_c > 1e-12) else None

    # Benchmark relative strength, Beta, Corr
    bench_m = _calc_benchmark_metrics(dates, closes, benchmark_bars)

    # Pivots & 20-day S/R
    piv_idx = -2 if n >= 2 else -1
    ph, pl, pc = highs[piv_idx], lows[piv_idx], closes[piv_idx]
    piv = (ph + pl + pc) / 3.0
    pivots = {
        "pivot": _rnd(piv, 4),
        "r1": _rnd(2.0 * piv - pl, 4),
        "r2": _rnd(piv + (ph - pl), 4),
        "s1": _rnd(2.0 * piv - ph, 4),
        "s2": _rnd(piv - (ph - pl), 4),
        "support20": _rnd(min(lows[-min(20, n):]), 4),
        "resistance20": _rnd(max(highs[-min(20, n):]), 4),
    }

    # Divergence
    divergence = _detect_divergence(highs, lows, rsi14_s, dif_s)

    # Weekly Resampling & Multi-Timeframe Resonance
    weekly_bars = _resample_weekly(dates, opens, highs, lows, closes, volumes)
    weekly_info: dict[str, Any] | None = None
    weekly_trend: str | None = None
    prev_weekly_trend: str | None = None
    if len(weekly_bars) >= 5:
        w_chart = calc_chart_indicators_series(weekly_bars, seed_state=None, boll_profile=profile)
        w_last_c = weekly_bars[-1]["close"]
        w_sma20 = w_chart["sma20"][-1]
        w_dif = w_chart["macd"]["dif"][-1]
        w_dea = w_chart["macd"]["dea"][-1]
        weekly_trend = _trend_dir(w_last_c, w_sma20, w_dif, w_dea) if w_sma20 is not None else None
        if len(weekly_bars) >= 21:
            prev_weekly_trend = _trend_dir(
                weekly_bars[-2]["close"],
                w_chart["sma20"][-2],
                w_chart["macd"]["dif"][-2],
                w_chart["macd"]["dea"][-2],
            )
        else:
            prev_weekly_trend = weekly_trend
        weekly_info = {
            "barCount": len(weekly_bars),
            "asOfDate": weekly_bars[-1]["date"],
            "sma5": _rnd(w_chart["sma5"][-1], 4),
            "sma10": _rnd(w_chart["sma10"][-1], 4),
            "sma20": _rnd(w_sma20, 4),
            "macdDif": _rnd(w_dif, 4),
            "macdDea": _rnd(w_dea, 4),
            "macdHist": _rnd(w_chart["macd"]["hist"][-1], 4),
            "rsi14": _rnd(w_chart["rsi"]["rsi14"][-1], 2),
            "kdjK": _rnd(w_chart["kdj"]["k"][-1], 2),
            "kdjD": _rnd(w_chart["kdj"]["d"][-1], 2),
            "kdjJ": _rnd(w_chart["kdj"]["j"][-1], 2),
            "trend": weekly_trend,
        }

    daily_trend = _trend_dir(last_c, sma20, dif, dea)
    prev_daily_trend = _trend_dir(
        prev_c,
        sma20_s[-2] if n >= 2 else None,
        p_dif,
        p_dea,
    )
    mtf_res = _mtf_resonance_label(daily_trend, weekly_trend)
    prev_mtf_res = _mtf_resonance_label(prev_daily_trend, prev_weekly_trend)

    out: dict[str, Any] = {
        "computeProfile": compute_profile,
        "barCount": n,
        "asOfDate": dates[-1],
        "bollProfile": profile,
        "adjustMethod": adjust_method,
        "sma5": _rnd(sma5, 4),
        "sma10": _rnd(sma10, 4),
        "sma20": _rnd(sma20, 4),
        "sma60": _rnd(sma60, 4),
        "sma120": _rnd(sma120, 4),
        "sma250": _rnd(sma250, 4),
        "ema12": _rnd(ema12_s[-1], 4),
        "ema26": _rnd(ema26_s[-1], 4),
        "ema50": _rnd(ema50_s[-1], 4),
        "ema200": _rnd(ema200_s[-1], 4),
        "maAlignment": ma_align,
        "ma20SlopePct": _rnd(ma20_slope, 2),
        "maCrosses": ma_crosses,
        "bias5": bias5,
        "bias20": bias20,
        "bias60": bias60,
        "bias250": bias250,
        "macd": {
            "dif": _rnd(dif, 4),
            "dea": _rnd(dea, 4),
            "hist": _rnd(hist, 4),
            "prevDif": _rnd(p_dif, 4),
            "prevDea": _rnd(p_dea, 4),
            "prevHist": _rnd(p_hist, 4),
            "signal": macd_sig,
            "zeroAxis": macd_zero,
            "histExpanding": hist_exp,
        },
        "rsi6": _rnd(rsi6, 2),
        "rsi12": _rnd(rsi12, 2),
        "rsi14": _rnd(rsi14, 2),
        "rsi24": _rnd(rsi24, 2),
        "prevRsi14": _rnd(prev_rsi14, 2),
        "rsiZone": rsi_zone,
        "rsi": {
            "rsi6": _rnd(rsi6, 2),
            "rsi12": _rnd(rsi12, 2),
            "rsi14": _rnd(rsi14, 2),
            "rsi24": _rnd(rsi24, 2),
            "prevRsi14": _rnd(prev_rsi14, 2),
            "zone": rsi_zone,
        },
        "kdj": {
            "k": _rnd(kv, 2),
            "d": _rnd(dv, 2),
            "j": _rnd(jv, 2),
            "prevK": _rnd(pkv, 2),
            "prevD": _rnd(pdv, 2),
            "prevJ": _rnd(pjv, 2),
            "signal": kdj_sig,
        },
        "boll": {
            "profile": profile,
            "mid": _rnd(b_mid, 4),
            "up": _rnd(b_up, 4),
            "low": _rnd(b_low, 4),
            "bandwidthPct": _rnd(b_bw, 2),
            "pctB": _rnd(b_pctb, 4),
            "position": b_pos,
            "breakSignal": b_break,
        },
        "atr14": _rnd(atr14, 4),
        "atrPct": _rnd(atr_pct, 2),
        "dmi": dmi_obj,
        "r2_20": _rnd(r2_20, 4),
        "obv": _rnd(obv_last, 2),
        "obvMa20": _rnd(obv_ma20, 2),
        "obvSlope20Pct": _rnd(obv_slope20, 2),
        "obvTrend": obv_trend,
        "vwap20": _rnd(vwap20, 4),
        "vwapBiasPct": vwap_bias,
        "vwapMethod": vwap_method,
        "volMa5": _rnd(vol_ma5, 2),
        "volMa5Prev": _rnd(vol_ma5_prev, 2),
        "volMa20": _rnd(vol_ma20, 2),
        "volRatio5": vol_ratio5,
        "intradayVolRatio": intraday_vr,
        "mfi14": _rnd(mfi14, 2),
        "cmf20": _rnd(cmf20, 4),
        "ret1d": _ret(1),
        "ret5d": _ret(5),
        "ret10d": _ret(10),
        "ret20d": _ret(20),
        "ret60d": _ret(60),
        "ret120d": _ret(120),
        "ret250d": _ret(250),
        "ret12mEx1m": ret12m_ex1m,
        "ytdRet": ytd_ret,
        "hv20": hv20,
        "hv60": hv60,
        "hv250": hv250,
        "downsideVol60": downside_vol60,
        "high52w": _rnd(high52w, 4),
        "low52w": _rnd(low52w, 4),
        "pos52wPct": pos52w,
        "ddFrom52wHighPct": dd52w,
        "range52w": {
            "high52w": _rnd(high52w, 4),
            "low52w": _rnd(low52w, 4),
            "pos52wPct": pos52w,
            "ddFrom52wHighPct": dd52w,
        },
        "maxDd250Pct": _rnd(max_dd, 2),
        "amplitudePct": amp_pct,
        "rs20": bench_m["rs20"],
        "rs60": bench_m["rs60"],
        "rs250": bench_m["rs250"],
        "beta60": bench_m["beta60"],
        "beta250": bench_m["beta250"],
        "corr60": bench_m["corr60"],
        "sharpe250": sharpe250,
        "pivots": pivots,
        "divergence": divergence,
        "weekly": weekly_info,
        "mtfResonance": mtf_res,
        "prevMtfResonance": prev_mtf_res,
    }
    out["techSummary"] = _build_tech_summary(out)
    out["live"] = {
        "price": _rnd(last_c, 4),
        "pct": out["ret1d"],
        "amplitudePct": amp_pct,
        "intradayVolRatio": intraday_vr,
        "turnover": None,
        "bias5": bias5,
        "bias20": bias20,
        "bias60": bias60,
        "bias250": bias250,
        "bollPctB": out["boll"]["pctB"],
        "ddFrom52wHighPct": dd52w,
        "pos52wPct": pos52w,
        "nearLimitUp": False,
        "nearLimitDown": False,
    }
    return out


def _infer_price_limit_pct(row: dict[str, Any]) -> float | None:
    explicit = _clean_float(row.get("priceLimitPct"))
    if explicit is not None and explicit > 0.0:
        return explicit
    market = str(row.get("market") or "").upper()
    if market != "CN":
        return None
    if row.get("assetType") == "INDEX":
        return None
    if row.get("isST"):
        return 5.0
    bt = str(row.get("boardType") or "").upper()
    if bt in ("GEM", "STAR"):
        return 20.0
    if bt == "BSE":
        return 30.0
    if bt == "MAIN":
        return 10.0
    return 10.0


def _update_live_indicators(
    base_ind: dict[str, Any] | None,
    quote: dict[str, Any] | None,
    row: dict[str, Any],
    session_meta: dict[str, Any] | None,
    last_bar_complete: bool = True,
) -> dict[str, Any] | None:
    """O(1) pure update of live technical metrics from latest quote (used in both full & fast paths)."""
    if not isinstance(base_ind, dict):
        return base_ind
    if not isinstance(quote, dict):
        return base_ind

    price = _clean_float(quote.get("price"))
    prev_close = _clean_float(quote.get("prevClose"))
    high = _clean_float(quote.get("high"))
    low = _clean_float(quote.get("low"))
    pct = _clean_float(quote.get("pct"))
    vol = _clean_float(quote.get("volume"))
    turnover = _clean_float(quote.get("turnover"))

    if pct is None and price is not None and prev_close is not None and prev_close > 1e-12:
        pct = (price / prev_close - 1.0) * 100.0

    amp_pct = base_ind.get("amplitudePct")
    if high is not None and low is not None and prev_close is not None and prev_close > 1e-12:
        amp_pct = _rnd((high - low) / prev_close * 100.0, 2)

    intraday_vr = base_ind.get("intradayVolRatio")
    q_vr = _clean_float(quote.get("volRatio"))
    sess_state = str((session_meta or {}).get("state") or "").upper() if isinstance(session_meta, dict) else ""
    sess_active = sess_state in ("OPEN", "TRADING", "MORNING", "AFTERNOON", "LUNCH_BREAK", "BREAK")
    vol_ma5_prev = _clean_float(base_ind.get("volMa5Prev"))
    vol_ma5 = _clean_float(base_ind.get("volMa5"))
    ref_vol_ma5 = vol_ma5 if (last_bar_complete and sess_active and vol_ma5 is not None) else (vol_ma5_prev if vol_ma5_prev is not None else vol_ma5)
    if vol is not None and ref_vol_ma5 is not None and ref_vol_ma5 > 1e-12:
        intraday_vr = _calc_intraday_vol_ratio(vol, ref_vol_ma5, session_meta, last_bar_complete)
    elif q_vr is not None:
        intraday_vr = _rnd(q_vr, 3)

    def _live_bias(ma_key: str) -> float | None:
        ma_v = _clean_float(base_ind.get(ma_key))
        if price is None or ma_v is None or ma_v <= 1e-12:
            return base_ind.get(f"bias{ma_key[3:]}")
        return _rnd((price / ma_v - 1.0) * 100.0, 2)

    bias5 = _live_bias("sma5")
    bias20 = _live_bias("sma20")
    bias60 = _live_bias("sma60")
    bias250 = _live_bias("sma250")

    boll = base_ind.get("boll")
    boll_out = dict(boll) if isinstance(boll, dict) else {}
    boll_pctb = boll_out.get("pctB")
    if price is not None and isinstance(boll, dict):
        b_up = _clean_float(boll.get("up"))
        b_low = _clean_float(boll.get("low"))
        b_mid = _clean_float(boll.get("mid"))
        if b_up is not None and b_low is not None and (b_up - b_low) > 1e-12:
            boll_pctb = _rnd((price - b_low) / (b_up - b_low), 4)
            boll_out["pctB"] = boll_pctb
            if price > b_up:
                boll_out["position"] = "ABOVE_UP"
                boll_out["breakSignal"] = "BREAK_UP"
            elif price < b_low:
                boll_out["position"] = "BELOW_LOW"
                boll_out["breakSignal"] = "BREAK_LOW"
            elif b_mid is not None and price >= b_mid:
                boll_out["position"] = "UPPER_HALF"
                boll_out["breakSignal"] = None
            else:
                boll_out["position"] = "LOWER_HALF"
                boll_out["breakSignal"] = None

    high52 = _clean_float(base_ind.get("high52w"))
    low52 = _clean_float(base_ind.get("low52w"))
    eff_h52 = max(high52, high if high is not None else price) if (high52 is not None and price is not None) else high52
    eff_l52 = min(low52, low if low is not None else price) if (low52 is not None and price is not None) else low52
    dd52 = base_ind.get("ddFrom52wHighPct")
    pos52 = base_ind.get("pos52wPct")
    if price is not None and eff_h52 is not None and eff_h52 > 1e-12:
        dd52 = _rnd((price / eff_h52 - 1.0) * 100.0, 2)
        if eff_l52 is not None and eff_h52 > eff_l52:
            pos52 = _rnd((price - eff_l52) / (eff_h52 - eff_l52) * 100.0, 2)

    limit_pct = _infer_price_limit_pct(row)
    near_up = False
    near_dn = False
    if limit_pct is not None and pct is not None:
        near_up = pct >= (limit_pct - 0.3)
        near_dn = pct <= -(limit_pct - 0.3)

    ind_out = dict(base_ind)
    ind_out["amplitudePct"] = amp_pct
    ind_out["intradayVolRatio"] = intraday_vr
    ind_out["bias5"] = bias5
    ind_out["bias20"] = bias20
    ind_out["bias60"] = bias60
    ind_out["bias250"] = bias250
    ind_out["boll"] = boll_out
    ind_out["ddFrom52wHighPct"] = dd52
    ind_out["pos52wPct"] = pos52
    ind_out["range52w"] = {
        "high52w": _rnd(eff_h52, 4),
        "low52w": _rnd(eff_l52, 4),
        "pos52wPct": pos52,
        "ddFrom52wHighPct": dd52,
    }
    ind_out["live"] = {
        "price": _rnd(price, 4),
        "pct": _rnd(pct, 2),
        "amplitudePct": amp_pct,
        "intradayVolRatio": intraday_vr,
        "turnover": _rnd(turnover, 4),
        "bias5": bias5,
        "bias20": bias20,
        "bias60": bias60,
        "bias250": bias250,
        "bollPctB": boll_pctb,
        "ddFrom52wHighPct": dd52,
        "pos52wPct": pos52,
        "nearLimitUp": near_up,
        "nearLimitDown": near_dn,
    }
    return ind_out


# =============================================================================
# 4. Tier-A 28 Cross-Market Fundamental Metrics & Adjustment Warning Matrix
# =============================================================================

def _pick_num(rec: dict[str, Any], *keys: str) -> float | None:
    for k in keys:
        if k in rec:
            v = _clean_float(rec[k])
            if v is not None:
                return v
    return None


def _norm_period_type(rec: dict[str, Any]) -> str:
    pt = str(rec.get("periodType") or rec.get("reportType") or "").strip().upper()
    if pt in ("FY", "ANNUAL", "YEAR", "10-K", "AR", "12M"):
        return "FY"
    if pt in ("H1", "SEMI", "INTERIM", "S1", "MID", "6M"):
        return "H1"
    if pt in ("3M",):
        return "Q1"
    if pt in ("9M",):
        return "Q3"
    if pt in ("Q1", "Q2", "Q3", "Q4"):
        return pt
    rd = str(rec.get("reportDate") or rec.get("endDate") or rec.get("periodEnd") or "")[:10]
    if len(rd) >= 10:
        mm = rd[5:7]
        if mm == "12":
            return "FY"
        if mm == "06":
            return "Q2"
        if mm == "03":
            return "Q1"
        if mm == "09":
            return "Q3"
    return pt or "UNKNOWN"


def _norm_period_record(raw: dict[str, Any], market: str, default_ccy: str | None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    rdate = str(raw.get("reportDate") or raw.get("periodEnd") or raw.get("endDate") or "").strip()[:10]
    if len(rdate) < 10:
        return None
    pt = _norm_period_type(raw)
    is_cum = raw.get("isCumulative")
    if is_cum is None:
        if pt == "FY":
            is_cum = True
        elif market in ("CN", "HK"):
            is_cum = True
        else:
            is_cum = False

    ocf = _pick_num(raw, "operatingCashFlow", "ocf", "cfo")
    capex = _pick_num(raw, "capex", "capitalExpenditure")
    fcf = _pick_num(raw, "freeCashFlow", "fcf")
    if fcf is None and ocf is not None and capex is not None:
        fcf = ocf - abs(capex)

    total_debt = _pick_num(raw, "totalDebt", "interestBearingDebt")
    if total_debt is None:
        st_d = _pick_num(raw, "shortTermDebt")
        lt_d = _pick_num(raw, "longTermDebt")
        if st_d is not None or lt_d is not None:
            total_debt = (st_d or 0.0) + (lt_d or 0.0)

    ebit = _pick_num(raw, "operatingIncome", "operatingProfit", "ebit")
    ebitda = _pick_num(raw, "ebitda")
    da = _pick_num(raw, "depreciationAndAmortization", "da")
    if ebitda is None and ebit is not None and da is not None:
        ebitda = ebit + abs(da)

    return {
        "reportDate": rdate,
        "noticeDate": str(raw.get("noticeDate") or raw.get("filingDate") or "")[:10] or None,
        "periodType": pt,
        "isCumulative": bool(is_cum),
        "fiscalYear": int(raw["fiscalYear"]) if isinstance(raw.get("fiscalYear"), int) else int(rdate[:4]),
        "monthDay": rdate[5:10],
        "reportCurrency": _norm_currency(raw.get("reportCurrency")) or default_ccy,
        "revenue": _pick_num(raw, "revenue", "totalRevenue", "operatingRevenue"),
        "grossProfit": _pick_num(raw, "grossProfit"),
        "operatingIncome": ebit,
        "netIncome": _pick_num(raw, "netIncome", "netIncomeAttributable", "netProfit", "parentNetProfit"),
        "deductedNetIncome": _pick_num(raw, "deductedNetIncome", "deductedNetProfit", "netIncomeNonGaap", "nonRecurringNetIncome"),
        "ebitda": ebitda,
        "interestExpense": _pick_num(raw, "interestExpense"),
        "rdExpense": _pick_num(raw, "rdExpense", "researchAndDevelopment"),
        "eps": _pick_num(raw, "eps", "epsDiluted", "epsBasic"),
        "dps": _pick_num(raw, "dps", "dividendPerShare"),
        "dividendsPaid": _pick_num(raw, "dividendsPaid", "cashDividends"),
        "totalAssets": _pick_num(raw, "totalAssets"),
        "totalLiabilities": _pick_num(raw, "totalLiabilities"),
        "totalEquity": _pick_num(raw, "totalEquity", "shareholdersEquity", "parentEquity"),
        "cash": _pick_num(raw, "cashAndEquivalents", "cash", "monetaryFunds"),
        "totalDebt": total_debt,
        "currentAssets": _pick_num(raw, "currentAssets"),
        "currentLiabilities": _pick_num(raw, "currentLiabilities"),
        "operatingCashFlow": ocf,
        "capex": capex,
        "freeCashFlow": fcf,
        # Reported ratio fallbacks
        "roe": _pick_num(raw, "roe", "roePct", "roeWeighted"),
        "roa": _pick_num(raw, "roa", "roaPct"),
        "grossMargin": _pick_num(raw, "grossMargin", "grossMarginPct"),
        "operatingMargin": _pick_num(raw, "operatingMargin", "operatingMarginPct"),
        "netMargin": _pick_num(raw, "netMargin", "netMarginPct"),
        "debtToAssets": _pick_num(raw, "debtToAssets", "debtToAssetPct", "debtRatio"),
        "currentRatio": _pick_num(raw, "currentRatio"),
        "revenueYoy": _pick_num(raw, "revenueYoy", "revenueYoyPct"),
        "netIncomeYoy": _pick_num(raw, "netIncomeYoy", "netProfitYoyPct", "netIncomeYoyPct"),
        "dividendYield": _pick_num(raw, "dividendYield", "dividendYieldPct"),
        "payoutRatio": _pick_num(raw, "payoutRatio", "dividendPayoutPct"),
    }


def _compute_ttm_flow(
    periods: list[dict[str, Any]],
    field: str,
) -> tuple[float | None, str]:
    """
    Compute cross-market TTM for a flow field across sorted-ascending periods.
    Supports:
    - Annual (FY)
    - Cumulative YTD (CN Q1/Q2/Q3, HK H1): Latest_YTD + Prior_FY - Prior_Year_Same_YTD
    - Standalone Quarterly (US 10-Q): sum of latest 4 standalone quarters, or YTD+FY bridge
    """
    valid = [p for p in periods if p.get(field) is not None]
    if not valid:
        return None, "MISSING"

    latest = valid[-1]
    pt = latest["periodType"]
    fy_list = [p for p in valid if p["periodType"] == "FY"]

    if pt == "FY":
        return float(latest[field]), "FY_EXACT"

    # Cumulative YTD (CN/HK)
    if latest["isCumulative"]:
        lat_yr = latest["fiscalYear"]
        lat_md = latest["monthDay"]
        prior_fy = None
        for p in reversed(fy_list):
            if p["reportDate"] < latest["reportDate"] and (lat_yr - p["fiscalYear"]) <= 1:
                prior_fy = p
                break
        prior_same = None
        for p in reversed(valid[:-1]):
            if p["fiscalYear"] == lat_yr - 1 and (p["periodType"] == pt or p["monthDay"] == lat_md):
                prior_same = p
                break
        if prior_fy is not None and prior_same is not None:
            return float(latest[field]) + float(prior_fy[field]) - float(prior_same[field]), "CUMULATIVE_YTD_BRIDGE"
        if fy_list:
            return float(fy_list[-1][field]), "LATEST_FY_FALLBACK"
        return None, "INSUFFICIENT_PERIODS"

    # Standalone quarterly (US 10-Q)
    standalone = [p for p in valid if not p["isCumulative"] and p["periodType"] in ("Q1", "Q2", "Q3", "Q4")]
    if len(standalone) >= 4:
        last4 = standalone[-4:]
        # Check span is roughly 1 year (240..420 days between first and fourth quarter end)
        span = epoch_day(last4[-1]["reportDate"]) - epoch_day(last4[0]["reportDate"])
        if 220 <= span <= 430:
            return sum(float(p[field]) for p in last4), "SUM_4Q"

    # Bridge standalone quarters with prior FY if Q4 is embedded inside FY
    lat_yr = latest["fiscalYear"]
    cur_yr_qs = [p for p in standalone if p["fiscalYear"] == lat_yr and p["reportDate"] <= latest["reportDate"]]
    prior_fy = next((p for p in reversed(fy_list) if p["fiscalYear"] == lat_yr - 1), None)
    if prior_fy is not None and cur_yr_qs:
        q_types = {p["periodType"] for p in cur_yr_qs}
        prior_same_qs = [p for p in standalone if p["fiscalYear"] == lat_yr - 1 and p["periodType"] in q_types]
        if len(prior_same_qs) == len(cur_yr_qs):
            val = sum(float(p[field]) for p in cur_yr_qs) + float(prior_fy[field]) - sum(float(p[field]) for p in prior_same_qs)
            return val, "QUARTER_FY_BRIDGE"

    if fy_list:
        return float(fy_list[-1][field]), "LATEST_FY_FALLBACK"
    return None, "INSUFFICIENT_PERIODS"


def _growth_with_tag(curr: float | None, prev: float | None) -> tuple[float | None, str]:
    """Growth percentage with explicit negative-base tagging."""
    if curr is None or prev is None:
        return None, "MISSING"
    if prev > 1e-12:
        g = (curr - prev) / prev * 100.0
        if curr <= 0.0:
            return _rnd(g, 2), "TURNED_LOSS"
        return _rnd(g, 2), "NORMAL"
    if prev <= 0.0 and curr > 0.0:
        return None, "TURNAROUND"
    if prev <= 0.0 and curr <= 0.0:
        return None, ("NARROWED_LOSS" if curr > prev else "WIDENED_LOSS")
    return None, "MISSING"


def _cagr3y_with_tag(fy_periods: list[dict[str, Any]], field: str) -> tuple[float | None, str]:
    valid_fy = [p for p in fy_periods if p.get(field) is not None]
    if len(valid_fy) < 4:
        return None, "MISSING"
    end_p = valid_fy[-1]
    start_p = valid_fy[-4]
    yrs = end_p["fiscalYear"] - start_p["fiscalYear"]
    if yrs <= 0:
        yrs = 3
    end_v = float(end_p[field])
    start_v = float(start_p[field])
    if start_v <= 0.0:
        return None, ("TURNAROUND" if end_v > 0.0 else "NEG_BASE")
    if end_v <= 0.0:
        return None, "TURNED_LOSS"
    cagr = ((end_v / start_v) ** (1.0 / yrs) - 1.0) * 100.0
    return _rnd(cagr, 2), "NORMAL"


def _build_kline_quality_warnings(
    row: dict[str, Any],
    kline_bars: list[dict[str, Any]] | None,
    currency_mismatch: bool,
    fx_report_to_trade: float | None,
) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = []
    km = row.get("klineMeta") if isinstance(row.get("klineMeta"), dict) else {}
    adj = str(km.get("adjustMethod") or "qfq_geometric")
    cnt = km.get("count")
    if cnt is None and isinstance(kline_bars, list):
        cnt = len(kline_bars)

    if adj == "qfq_raw":
        has_non_pos = False
        if isinstance(kline_bars, list):
            for b in kline_bars:
                lo = _clean_float(b.get("low")) if isinstance(b, dict) else None
                if lo is not None and lo <= 0.0:
                    has_non_pos = True
                    break
        if has_non_pos:
            warnings.append({"code": "QFQ_NON_POSITIVE_PRICE", "severity": "HIGH", "detail": "算术前复权存在<=0价格，收益率失真"})
        else:
            warnings.append({"code": "QFQ_RAW_ARITHMETIC", "severity": "INFO", "detail": "使用算术前复权"})
    elif adj == "unadjusted":
        warnings.append({"code": "UNADJUSTED_KLINE", "severity": "WARN", "detail": "不复权K线，除权除息处技术指标可能跳变"})
        if isinstance(kline_bars, list) and len(kline_bars) >= 2:
            for i in range(1, len(kline_bars)):
                c0 = _clean_float(kline_bars[i - 1].get("close"))
                c1 = _clean_float(kline_bars[i].get("close"))
                if c0 is not None and c1 is not None and c0 > 1e-12:
                    if abs(c1 / c0 - 1.0) > 0.45:
                        warnings.append({"code": "SUSPECTED_UNADJUSTED_SPLIT", "severity": "HIGH", "detail": f"疑似未复权拆股/分红跳空({kline_bars[i].get('date')})"})
                        break
    elif adj == "hfq":
        warnings.append({"code": "HFQ_PRICE_SCALE", "severity": "INFO", "detail": "后复权价格口径与现价不同"})

    if isinstance(cnt, int):
        if cnt < 60:
            warnings.append({"code": "SHORT_HISTORY_LT_60", "severity": "WARN", "detail": f"K线仅{cnt}根，长周期指标受限"})
        elif cnt < 250:
            warnings.append({"code": "SHORT_HISTORY_LT_250", "severity": "INFO", "detail": f"K线仅{cnt}根，MA250/52周范围不完整"})

    if km.get("isStale"):
        warnings.append({"code": "STALE_KLINE", "severity": "WARN", "detail": "K线缓存已过期"})
    if km.get("qualityWarning"):
        warnings.append({"code": "UPSTREAM_KLINE_WARNING", "severity": "WARN", "detail": str(km["qualityWarning"])})

    if currency_mismatch:
        if fx_report_to_trade is None:
            warnings.append({"code": "FX_CONVERSION_MISSING", "severity": "HIGH", "detail": "财报币种与交易币种不一致且缺少汇率"})
        else:
            warnings.append({"code": "REPORT_QUOTE_CURRENCY_MISMATCH", "severity": "INFO", "detail": "财报币种已按实时汇率折算为交易币种"})

    return warnings


def _empty_fundamental_metrics(
    row: dict[str, Any],
    exempt_profile: str | None,
    exempt_metrics: list[str],
    warnings: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "status": "exempt" if exempt_profile in ("ETF", "INDEX") else "unavailable",
        "reportDate": None,
        "noticeDate": None,
        "periodType": None,
        "periodComparisonWarning": None,
        "accountingStandard": None,
        "reportCurrency": None,
        "tradeCurrency": _norm_currency((row.get("quote") or {}).get("currency") or row.get("currency")),
        "currencyMismatchWithQuote": False,
        "fxReportToTrade": 1.0,
        "ttmMethod": None,
        "valuationBasis": "EXEMPT" if exempt_profile in ("ETF", "INDEX") else "QUOTE_FALLBACK",
        "exemptProfile": exempt_profile,
        "exemptMetrics": exempt_metrics,
        "qualityWarnings": warnings,
        "dataCoveragePct": 0.0,
        # 28 Tier-A metrics
        "peTtm": None, "peStatus": None, "pb": None, "psTtm": None, "pcfTtm": None, "pfcfTtm": None,
        "evEbitda": None, "earningsYieldPct": None, "fcfYieldPct": None,
        "dividendYieldPct": None, "payoutRatioPct": None,
        "roeTtmPct": None, "roaTtmPct": None, "roicPct": None,
        "grossMarginPct": None, "operatingMarginPct": None, "netMarginPct": None, "assetTurnover": None,
        "revenueYoyPct": None, "revenueYoyTag": "MISSING",
        "netIncomeYoyPct": None, "netIncomeYoyTag": "MISSING",
        "deductedNetIncomeYoyPct": None, "deductedNetIncomeYoyTag": "MISSING",
        "revenueCagr3yPct": None, "revenueCagr3yTag": "MISSING",
        "netIncomeCagr3yPct": None, "netIncomeCagr3yTag": "MISSING",
        "ocfToNetIncome": None, "fcfToNetIncome": None, "rdRatioPct": None,
        "debtToAssetsPct": None, "currentRatio": None, "netDebtToEbitda": None,
        "peg": None,
        # Cached TTM denominators (in reportCurrency) for O(1) enrich_quotes_fast dynamic valuation
        "_ttmBase": None,
    }


def calc_fundamental_metrics(
    row: dict[str, Any],
    fx_rates: dict[str, Any] | None,
    kline_bars: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Calculate Tier-A 28 Cross-Market Fundamental Metrics with TTM, FX, ADR & Sector Exemptions."""
    asset_type = str(row.get("assetType") or "EQUITY").upper()
    sector_type = str(row.get("sectorType") or "NON_FINANCIAL").upper()
    market = str(row.get("market") or "").upper()
    is_adr = bool(row.get("isADR")) or asset_type == "ADR"
    quote = row.get("quote") if isinstance(row.get("quote"), dict) else {}
    trade_ccy = _norm_currency(quote.get("currency") or row.get("currency"))

    # ETF / INDEX exemption
    if asset_type in _EXEMPT_ASSET_TYPES:
        warnings = _build_kline_quality_warnings(row, kline_bars, False, 1.0)
        res = _empty_fundamental_metrics(row, asset_type, ["ALL_CORPORATE"], warnings)
        if asset_type == "ETF" and isinstance(row.get("etfMeta"), dict):
            res["etfMeta"] = dict(row["etfMeta"])
            dy = _clean_float(row["etfMeta"].get("dividendYieldTtm"))
            if dy is not None:
                res["dividendYieldPct"] = _rnd(dy, 2)
        return res

    exempt_profile: str | None = None
    exempt_set: set[str] = set()
    if sector_type in _BANK_INS_BROKER:
        exempt_profile = sector_type
        exempt_set.update({"pfcfTtm", "evEbitda", "fcfYieldPct", "roicPct", "grossMarginPct", "assetTurnover", "fcfToNetIncome", "currentRatio", "netDebtToEbitda"})
        if sector_type in _BANK_INS:
            exempt_set.update({"pcfTtm", "operatingMarginPct", "ocfToNetIncome"})
    elif sector_type == "REIT" or asset_type == "REIT":
        exempt_profile = "REIT"
        exempt_set.update({"grossMarginPct"})

    fund = row.get("fundamentals") if isinstance(row.get("fundamentals"), dict) else {}
    report_ccy = _norm_currency(fund.get("reportCurrency")) or trade_ccy
    currency_mismatch = bool(report_ccy and trade_ccy and report_ccy != trade_ccy)
    if fund.get("currencyMismatchWithQuote") is True:
        currency_mismatch = True

    fx_r2t = _get_fx_rate(fx_rates, report_ccy, trade_ccy, use_prev=False) if (report_ccy and trade_ccy) else 1.0
    if report_ccy == trade_ccy:
        fx_r2t = 1.0

    warnings = _build_kline_quality_warnings(row, kline_bars, currency_mismatch, fx_r2t)

    # Collect & deduplicate periods chronologically ascending
    raw_list: list[dict[str, Any]] = []
    if isinstance(fund.get("history"), list):
        raw_list.extend(fund["history"])
    if isinstance(fund.get("latest"), dict):
        raw_list.append(fund["latest"])

    by_date: dict[str, dict[str, Any]] = {}
    for item in raw_list:
        rec = _norm_period_record(item, market, report_ccy)
        if rec is None:
            continue
        rd = rec["reportDate"]
        if rd not in by_date:
            by_date[rd] = rec
        else:
            # Merge missing fields from richer record
            existing = by_date[rd]
            for k, v in rec.items():
                if existing.get(k) is None and v is not None:
                    existing[k] = v

    periods = [by_date[k] for k in sorted(by_date.keys())]
    total_cap = _clean_float(quote.get("totalCap"))
    price = _clean_float(quote.get("price"))

    if not periods:
        # Fallback to quote-level PE/PB if multi-period financials unavailable
        res = _empty_fundamental_metrics(row, exempt_profile, sorted(exempt_set), warnings)
        if isinstance(fund.get("latest"), dict):
            fb_pt = _norm_period_type(fund["latest"])
            if fb_pt and fb_pt != "UNKNOWN":
                res["periodType"] = fb_pt
        res["reportCurrency"] = report_ccy
        res["currencyMismatchWithQuote"] = currency_mismatch
        res["fxReportToTrade"] = _rnd(fx_r2t, 6)
        q_pe = _clean_float(quote.get("peTtm"))
        q_pb = _clean_float(quote.get("pb"))
        if q_pe is not None and q_pe > 0.0:
            res["peTtm"] = _rnd(q_pe, 2)
            res["peStatus"] = "POSITIVE"
            res["earningsYieldPct"] = _rnd(100.0 / q_pe, 2)
        elif q_pe is not None and q_pe < 0.0:
            res["peStatus"] = "LOSS"
        if q_pb is not None and q_pb > 0.0:
            res["pb"] = _rnd(q_pb, 2)
        return res

    latest = periods[-1]
    fy_periods = [p for p in periods if p["periodType"] == "FY"]

    # TTM Flows (in reportCurrency)
    rev_ttm, ttm_method = _compute_ttm_flow(periods, "revenue")
    gp_ttm, _ = _compute_ttm_flow(periods, "grossProfit")
    op_ttm, _ = _compute_ttm_flow(periods, "operatingIncome")
    ni_ttm, ni_method = _compute_ttm_flow(periods, "netIncome")
    if ttm_method == "MISSING" and ni_method != "MISSING":
        ttm_method = ni_method
    ebitda_ttm, _ = _compute_ttm_flow(periods, "ebitda")
    ocf_ttm, _ = _compute_ttm_flow(periods, "operatingCashFlow")
    fcf_ttm, _ = _compute_ttm_flow(periods, "freeCashFlow")
    div_ttm, _ = _compute_ttm_flow(periods, "dividendsPaid")
    rd_ttm, _ = _compute_ttm_flow(periods, "rdExpense")
    int_ttm, _ = _compute_ttm_flow(periods, "interestExpense")

    # Balance sheet latest (fallback to most recent period with non-null BS item, e.g. US ADR FY) & prior-year average
    def _latest_bs(field: str) -> float | None:
        for p in reversed(periods):
            v = p.get(field)
            if v is not None:
                return float(v)
        return None

    eq_latest = _latest_bs("totalEquity")
    assets_latest = _latest_bs("totalAssets")
    liab_latest = _latest_bs("totalLiabilities")
    cash_latest = _latest_bs("cash")
    debt_latest = _latest_bs("totalDebt")
    ca_latest = _latest_bs("currentAssets")
    cl_latest = _latest_bs("currentLiabilities")

    # Prior-year same period for YoY & avg balance sheet
    prior_yoy = None
    for p in reversed(periods[:-1]):
        if p["fiscalYear"] == latest["fiscalYear"] - 1 and (
            p["periodType"] == latest["periodType"] or p["monthDay"] == latest["monthDay"]
        ):
            prior_yoy = p
            break

    avg_eq = (
        0.5 * (eq_latest + prior_yoy["totalEquity"])
        if (eq_latest is not None and prior_yoy is not None and prior_yoy.get("totalEquity") is not None)
        else eq_latest
    )
    avg_assets = (
        0.5 * (assets_latest + prior_yoy["totalAssets"])
        if (assets_latest is not None and prior_yoy is not None and prior_yoy.get("totalAssets") is not None)
        else assets_latest
    )

    # Helper to convert reportCurrency -> tradeCurrency
    def _to_trade(v: float | None) -> float | None:
        if v is None or fx_r2t is None:
            return None
        return v * fx_r2t

    # Valuation basis (ADR anti-split protection uses totalCap / full-company totals!)
    val_basis = "TOTAL_CAP_ADR_SAFE" if is_adr else "TOTAL_CAP_TTM"

    ni_trade = _to_trade(ni_ttm)
    eq_trade = _to_trade(eq_latest)
    rev_trade = _to_trade(rev_ttm)
    ocf_trade = _to_trade(ocf_ttm)
    fcf_trade = _to_trade(fcf_ttm)
    ebitda_trade = _to_trade(ebitda_ttm)
    div_trade = _to_trade(abs(div_ttm) if div_ttm is not None else None)
    debt_trade = _to_trade(debt_latest)
    cash_trade = _to_trade(cash_latest)

    # 1..8 Valuation
    pe_ttm: float | None = None
    pe_status: str | None = None
    if total_cap is not None and total_cap > 0.0 and ni_trade is not None:
        if ni_trade > 0.0:
            pe_ttm = _rnd(total_cap / ni_trade, 2)
            pe_status = "POSITIVE"
        else:
            pe_ttm = None
            pe_status = "LOSS"
    else:
        q_pe = _clean_float(quote.get("peTtm"))
        if q_pe is not None and q_pe > 0.0:
            pe_ttm = _rnd(q_pe, 2)
            pe_status = "POSITIVE"
        elif q_pe is not None and q_pe < 0.0:
            pe_status = "LOSS"

    pb: float | None = None
    if total_cap is not None and total_cap > 0.0 and eq_trade is not None and eq_trade > 0.0:
        pb = _rnd(total_cap / eq_trade, 2)
    else:
        q_pb = _clean_float(quote.get("pb"))
        if q_pb is not None and q_pb > 0.0:
            pb = _rnd(q_pb, 2)

    ps_ttm = _rnd(total_cap / rev_trade, 2) if (total_cap and total_cap > 0.0 and rev_trade and rev_trade > 0.0) else None
    pcf_ttm = None if "pcfTtm" in exempt_set else (
        _rnd(total_cap / ocf_trade, 2) if (total_cap and total_cap > 0.0 and ocf_trade and ocf_trade > 0.0) else None
    )
    pfcf_ttm = None if "pfcfTtm" in exempt_set else (
        _rnd(total_cap / fcf_trade, 2) if (total_cap and total_cap > 0.0 and fcf_trade and fcf_trade > 0.0) else None
    )

    ev_ebitda: float | None = None
    if "evEbitda" not in exempt_set and total_cap and total_cap > 0.0 and ebitda_trade and ebitda_trade > 0.0:
        ev = total_cap + (debt_trade or 0.0) - (cash_trade or 0.0)
        if ev > 0.0:
            ev_ebitda = _rnd(ev / ebitda_trade, 2)

    earnings_yield: float | None = None
    if total_cap and total_cap > 0.0 and ni_trade is not None:
        earnings_yield = _rnd(ni_trade / total_cap * 100.0, 2)
    elif pe_ttm is not None and pe_ttm > 0.0:
        earnings_yield = _rnd(100.0 / pe_ttm, 2)

    fcf_yield = None if "fcfYieldPct" in exempt_set else (
        _rnd(fcf_trade / total_cap * 100.0, 2) if (total_cap and total_cap > 0.0 and fcf_trade is not None) else None
    )

    # 9..10 Shareholder Return
    div_yield: float | None = None
    if total_cap and total_cap > 0.0 and div_trade is not None and div_trade >= 0.0:
        div_yield = _rnd(div_trade / total_cap * 100.0, 2)
    elif not is_adr and price and price > 0.0 and latest["dps"] is not None and fx_r2t is not None:
        div_yield = _rnd(abs(latest["dps"]) * fx_r2t / price * 100.0, 2)
    elif latest["dividendYield"] is not None:
        div_yield = _rnd(latest["dividendYield"], 2)

    payout_ratio: float | None = None
    if div_ttm is not None and ni_ttm is not None and ni_ttm > 0.0:
        payout_ratio = _rnd(abs(div_ttm) / ni_ttm * 100.0, 2)
    elif latest["payoutRatio"] is not None:
        payout_ratio = _rnd(latest["payoutRatio"], 2)

    # 11..17 Profitability & Efficiency (same-currency ratios, no FX bias!)
    roe = _rnd(ni_ttm / avg_eq * 100.0, 2) if (ni_ttm is not None and avg_eq is not None and avg_eq > 0.0) else _rnd(latest["roe"], 2)
    roa = _rnd(ni_ttm / avg_assets * 100.0, 2) if (ni_ttm is not None and avg_assets is not None and avg_assets > 0.0) else _rnd(latest["roa"], 2)

    roic: float | None = None
    if "roicPct" not in exempt_set and eq_latest is not None:
        inv_cap = eq_latest + (debt_latest or 0.0) - (cash_latest or 0.0)
        if inv_cap > 0.0:
            nopat = None
            if op_ttm is not None:
                nopat = op_ttm * 0.75
            elif ni_ttm is not None:
                nopat = ni_ttm + (abs(int_ttm) * 0.75 if int_ttm is not None else 0.0)
            if nopat is not None:
                roic = _rnd(nopat / inv_cap * 100.0, 2)

    gross_margin = None if "grossMarginPct" in exempt_set else (
        _rnd(gp_ttm / rev_ttm * 100.0, 2) if (gp_ttm is not None and rev_ttm is not None and rev_ttm > 0.0) else _rnd(latest["grossMargin"], 2)
    )
    op_margin = None if "operatingMarginPct" in exempt_set else (
        _rnd(op_ttm / rev_ttm * 100.0, 2) if (op_ttm is not None and rev_ttm is not None and rev_ttm > 0.0) else _rnd(latest["operatingMargin"], 2)
    )
    net_margin = (
        _rnd(ni_ttm / rev_ttm * 100.0, 2) if (ni_ttm is not None and rev_ttm is not None and rev_ttm > 0.0) else _rnd(latest["netMargin"], 2)
    )
    asset_turnover = None if "assetTurnover" in exempt_set else (
        _rnd(rev_ttm / avg_assets, 3) if (rev_ttm is not None and avg_assets is not None and avg_assets > 0.0) else None
    )

    # 18..22 Growth (with negative-base tagging)
    rev_yoy, rev_yoy_tag = _growth_with_tag(
        latest["revenue"],
        prior_yoy["revenue"] if prior_yoy else None,
    )
    if rev_yoy is None and rev_yoy_tag == "MISSING" and latest["revenueYoy"] is not None:
        rev_yoy = _rnd(latest["revenueYoy"], 2)
        rev_yoy_tag = "REPORTED"

    ni_yoy, ni_yoy_tag = _growth_with_tag(
        latest["netIncome"],
        prior_yoy["netIncome"] if prior_yoy else None,
    )
    if ni_yoy is None and ni_yoy_tag == "MISSING" and latest["netIncomeYoy"] is not None:
        ni_yoy = _rnd(latest["netIncomeYoy"], 2)
        ni_yoy_tag = "REPORTED"

    ded_yoy, ded_yoy_tag = _growth_with_tag(
        latest["deductedNetIncome"],
        prior_yoy["deductedNetIncome"] if prior_yoy else None,
    )
    rev_cagr3, rev_cagr3_tag = _cagr3y_with_tag(fy_periods, "revenue")
    ni_cagr3, ni_cagr3_tag = _cagr3y_with_tag(fy_periods, "netIncome")

    # 23..25 Quality & Cash Flow
    ocf_to_ni = None if "ocfToNetIncome" in exempt_set else (
        _rnd(ocf_ttm / ni_ttm, 3) if (ocf_ttm is not None and ni_ttm is not None and ni_ttm > 0.0) else None
    )
    fcf_to_ni = None if "fcfToNetIncome" in exempt_set else (
        _rnd(fcf_ttm / ni_ttm, 3) if (fcf_ttm is not None and ni_ttm is not None and ni_ttm > 0.0) else None
    )
    rd_ratio = _rnd(abs(rd_ttm) / rev_ttm * 100.0, 2) if (rd_ttm is not None and rev_ttm is not None and rev_ttm > 0.0) else None

    # 26..28 Solvency & Leverage
    debt_to_assets = (
        _rnd(liab_latest / assets_latest * 100.0, 2)
        if (liab_latest is not None and assets_latest is not None and assets_latest > 0.0)
        else _rnd(latest["debtToAssets"], 2)
    )
    curr_ratio = None if "currentRatio" in exempt_set else (
        _rnd(ca_latest / cl_latest, 3)
        if (ca_latest is not None and cl_latest is not None and cl_latest > 0.0)
        else _rnd(latest["currentRatio"], 3)
    )
    net_debt_ebitda: float | None = None
    if "netDebtToEbitda" not in exempt_set and ebitda_ttm is not None and ebitda_ttm > 0.0 and (debt_latest is not None or cash_latest is not None):
        net_debt = (debt_latest or 0.0) - (cash_latest or 0.0)
        net_debt_ebitda = _rnd(net_debt / ebitda_ttm, 3)

    peg = _rnd(pe_ttm / ni_cagr3, 3) if (pe_ttm is not None and pe_ttm > 0.0 and ni_cagr3 is not None and ni_cagr3 > 0.0) else None

    metric_keys = (
        "peTtm", "pb", "psTtm", "pcfTtm", "pfcfTtm", "evEbitda", "earningsYieldPct", "fcfYieldPct",
        "dividendYieldPct", "payoutRatioPct",
        "roeTtmPct", "roaTtmPct", "roicPct", "grossMarginPct", "operatingMarginPct", "netMarginPct", "assetTurnover",
        "revenueYoyPct", "netIncomeYoyPct", "deductedNetIncomeYoyPct", "revenueCagr3yPct", "netIncomeCagr3yPct",
        "ocfToNetIncome", "fcfToNetIncome", "rdRatioPct",
        "debtToAssetsPct", "currentRatio", "netDebtToEbitda",
    )

    out: dict[str, Any] = {
        "status": "ok",
        "reportDate": latest["reportDate"],
        "noticeDate": latest["noticeDate"],
        "periodType": latest["periodType"],
        "periodComparisonWarning": None,
        "accountingStandard": fund.get("accountingStandard"),
        "reportCurrency": report_ccy,
        "tradeCurrency": trade_ccy,
        "currencyMismatchWithQuote": currency_mismatch,
        "fxReportToTrade": _rnd(fx_r2t, 6),
        "ttmMethod": ttm_method,
        "valuationBasis": val_basis,
        "exemptProfile": exempt_profile,
        "exemptMetrics": sorted(exempt_set),
        "qualityWarnings": warnings,
        "peTtm": pe_ttm,
        "peStatus": pe_status,
        "pb": pb,
        "psTtm": ps_ttm,
        "pcfTtm": pcf_ttm,
        "pfcfTtm": pfcf_ttm,
        "evEbitda": ev_ebitda,
        "earningsYieldPct": earnings_yield,
        "fcfYieldPct": fcf_yield,
        "dividendYieldPct": div_yield,
        "payoutRatioPct": payout_ratio,
        "roeTtmPct": roe,
        "roaTtmPct": roa,
        "roicPct": roic,
        "grossMarginPct": gross_margin,
        "operatingMarginPct": op_margin,
        "netMarginPct": net_margin,
        "assetTurnover": asset_turnover,
        "revenueYoyPct": rev_yoy,
        "revenueYoyTag": rev_yoy_tag,
        "netIncomeYoyPct": ni_yoy,
        "netIncomeYoyTag": ni_yoy_tag,
        "deductedNetIncomeYoyPct": ded_yoy,
        "deductedNetIncomeYoyTag": ded_yoy_tag,
        "revenueCagr3yPct": rev_cagr3,
        "revenueCagr3yTag": rev_cagr3_tag,
        "netIncomeCagr3yPct": ni_cagr3,
        "netIncomeCagr3yTag": ni_cagr3_tag,
        "ocfToNetIncome": ocf_to_ni,
        "fcfToNetIncome": fcf_to_ni,
        "rdRatioPct": rd_ratio,
        "debtToAssetsPct": debt_to_assets,
        "currentRatio": curr_ratio,
        "netDebtToEbitda": net_debt_ebitda,
        "peg": peg,
        "_ttmBase": {
            "niTtm": ni_ttm,
            "eqLatest": eq_latest,
            "revTtm": rev_ttm,
            "ocfTtm": ocf_ttm,
            "fcfTtm": fcf_ttm,
            "ebitdaTtm": ebitda_ttm,
            "divTtm": abs(div_ttm) if div_ttm is not None else None,
            "debtLatest": debt_latest,
            "cashLatest": cash_latest,
            "dps": abs(latest["dps"]) if latest["dps"] is not None else None,
            "isAdr": is_adr,
        },
    }

    applicable = [k for k in metric_keys if k not in exempt_set]
    present = sum(1 for k in applicable if out.get(k) is not None)
    out["dataCoveragePct"] = _rnd((present / len(applicable) * 100.0) if applicable else 0.0, 1)
    return out


def annotate_period_comparison_warnings(rows: list[dict[str, Any]]) -> None:
    """
    Detect heterogeneous financial report `periodType` mixing within each market
    (e.g., H1 mixed with Q3 or FY) and annotate `fundamentalMetrics["periodComparisonWarning"]`
    so raw period YoY growth rates are not naively cross-compared across mismatched periods.
    """
    market_pts: dict[str, set[str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        fm = row.get("fundamentalMetrics")
        if not isinstance(fm, dict) or fm.get("status") != "ok":
            continue
        pt = fm.get("periodType")
        if not pt or pt == "UNKNOWN":
            continue
        mkt = str(row.get("market") or "UNKNOWN").upper()
        market_pts.setdefault(mkt, set()).add(str(pt))

    for row in rows:
        if not isinstance(row, dict):
            continue
        fm = row.get("fundamentalMetrics")
        if not isinstance(fm, dict):
            continue
        mkt = str(row.get("market") or "UNKNOWN").upper()
        pts = market_pts.get(mkt)
        pt = fm.get("periodType")
        if fm.get("status") == "ok" and pt and pt != "UNKNOWN" and pts and len(pts) > 1:
            pts_str = "/".join(sorted(pts))
            msg = (
                f"{mkt}市场存在异构财报期({pts_str})混合（当前标的为{pt}），"
                "避免直接横比不同报告期原始增速，建议优先比较TTM口径指标"
            )
            fm["periodComparisonWarning"] = msg
            qws = list(fm.get("qualityWarnings") or [])
            if not any(isinstance(w, dict) and w.get("code") == "HETEROGENEOUS_PERIOD_TYPE_IN_MARKET" for w in qws):
                qws.append({
                    "code": "HETEROGENEOUS_PERIOD_TYPE_IN_MARKET",
                    "severity": "INFO",
                    "detail": msg,
                })
                fm["qualityWarnings"] = qws
        else:
            fm["periodComparisonWarning"] = None


def _update_fast_valuation(
    prev_fm: dict[str, Any] | None,
    quote: dict[str, Any] | None,
    fx_rates: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """O(1) update of dynamic valuation ratios in enrich_quotes_fast."""
    if not isinstance(prev_fm, dict) or not isinstance(quote, dict):
        return prev_fm
    if prev_fm.get("status") == "exempt":
        return prev_fm
    base = prev_fm.get("_ttmBase")
    total_cap = _clean_float(quote.get("totalCap"))
    if not isinstance(base, dict) or total_cap is None or total_cap <= 0.0:
        return prev_fm

    rep_ccy = prev_fm.get("reportCurrency")
    trd_ccy = prev_fm.get("tradeCurrency")
    fx = _get_fx_rate(fx_rates, rep_ccy, trd_ccy, use_prev=False)
    if fx is None:
        fx = _clean_float(prev_fm.get("fxReportToTrade"))
    if fx is None or fx <= 0.0:
        return prev_fm

    exempt = set(prev_fm.get("exemptMetrics") or [])
    fm = dict(prev_fm)
    fm["fxReportToTrade"] = _rnd(fx, 6)

    ni_t = base["niTtm"] * fx if base.get("niTtm") is not None else None
    eq_t = base["eqLatest"] * fx if base.get("eqLatest") is not None else None
    rev_t = base["revTtm"] * fx if base.get("revTtm") is not None else None
    ocf_t = base["ocfTtm"] * fx if base.get("ocfTtm") is not None else None
    fcf_t = base["fcfTtm"] * fx if base.get("fcfTtm") is not None else None
    ebitda_t = base["ebitdaTtm"] * fx if base.get("ebitdaTtm") is not None else None
    div_t = base["divTtm"] * fx if base.get("divTtm") is not None else None

    if ni_t is not None:
        if ni_t > 0.0:
            fm["peTtm"] = _rnd(total_cap / ni_t, 2)
            fm["peStatus"] = "POSITIVE"
        else:
            fm["peTtm"] = None
            fm["peStatus"] = "LOSS"
        fm["earningsYieldPct"] = _rnd(ni_t / total_cap * 100.0, 2)
    if eq_t is not None and eq_t > 0.0:
        fm["pb"] = _rnd(total_cap / eq_t, 2)
    if rev_t is not None and rev_t > 0.0:
        fm["psTtm"] = _rnd(total_cap / rev_t, 2)
    if "pcfTtm" not in exempt and ocf_t is not None and ocf_t > 0.0:
        fm["pcfTtm"] = _rnd(total_cap / ocf_t, 2)
    if "pfcfTtm" not in exempt and fcf_t is not None and fcf_t > 0.0:
        fm["pfcfTtm"] = _rnd(total_cap / fcf_t, 2)
    if "fcfYieldPct" not in exempt and fcf_t is not None:
        fm["fcfYieldPct"] = _rnd(fcf_t / total_cap * 100.0, 2)
    if "evEbitda" not in exempt and ebitda_t is not None and ebitda_t > 0.0:
        debt_t = (base["debtLatest"] * fx) if base.get("debtLatest") is not None else 0.0
        cash_t = (base["cashLatest"] * fx) if base.get("cashLatest") is not None else 0.0
        ev = total_cap + debt_t - cash_t
        fm["evEbitda"] = _rnd(ev / ebitda_t, 2) if ev > 0.0 else None
    if div_t is not None:
        fm["dividendYieldPct"] = _rnd(div_t / total_cap * 100.0, 2)
    return fm


# =============================================================================
# 5. Six-Factor Within-Market Standardization & Slider Engine
# =============================================================================

_SUB_FACTOR_SPEC: dict[str, list[tuple[str, int, frozenset[str]]]] = {
    "value": [
        ("earningsYieldPct", 1, frozenset()),
        ("bookToPricePct", 1, frozenset()),
        ("salesToPricePct", 1, frozenset()),
        ("fcfYieldPct", 1, _BANK_INS_BROKER),
        ("dividendYieldPct", 1, frozenset()),
    ],
    "quality": [
        ("roeTtmPct", 1, frozenset()),
        ("roaTtmPct", 1, frozenset()),
        ("grossMarginPct", 1, _FIN_REIT),
        ("netMarginPct", 1, frozenset()),
        ("ocfToNetIncome", 1, _BANK_INS),
        ("debtToAssetsPct", -1, _BANK_INS_BROKER),
    ],
    "growth": [
        ("revenueYoyPct", 1, frozenset()),
        ("netIncomeYoyPct", 1, frozenset()),
        ("revenueCagr3yPct", 1, frozenset()),
        ("netIncomeCagr3yPct", 1, frozenset()),
    ],
    "momentum": [
        ("ret12mEx1m", 1, frozenset()),
        ("ret60d", 1, frozenset()),
        ("ret20d", 1, frozenset()),
        ("rs60", 1, frozenset()),
    ],
    "lowVol": [
        ("hv60", -1, frozenset()),
        ("downsideVol60", -1, frozenset()),
        ("maxDd250Pct", 1, frozenset()),
        ("beta250", -1, frozenset()),
    ],
    "priceVol": [
        ("cmf20", 1, frozenset()),
        ("vwapBiasPct", 1, frozenset()),
        ("mfi14", 1, frozenset()),
        ("obvSlope20Pct", 1, frozenset()),
    ],
}


def _normalize_weights(weights: dict[str, Any] | None) -> dict[str, float]:
    raw: dict[str, float] = {}
    src = weights if isinstance(weights, dict) else DEFAULT_FACTOR_WEIGHTS
    for k in FACTOR_CLUSTERS:
        v = _clean_float(src.get(k))
        raw[k] = v if (v is not None and v >= 0.0) else 0.0
    total = sum(raw.values())
    if total <= 1e-12:
        return dict(DEFAULT_FACTOR_WEIGHTS)
    return {k: raw[k] / total for k in FACTOR_CLUSTERS}


def _extract_raw_subfactor(row: dict[str, Any], metric: str) -> float | None:
    fm = row.get("fundamentalMetrics") if isinstance(row.get("fundamentalMetrics"), dict) else {}
    ind = row.get("indicators") if isinstance(row.get("indicators"), dict) else {}

    if metric == "bookToPricePct":
        pb = _clean_float(fm.get("pb"))
        return (100.0 / pb) if (pb is not None and pb > 0.0) else None
    if metric == "salesToPricePct":
        ps = _clean_float(fm.get("psTtm"))
        return (100.0 / ps) if (ps is not None and ps > 0.0) else None
    if metric in fm:
        return _clean_float(fm.get(metric))
    if metric in ind:
        return _clean_float(ind.get(metric))
    return None


def _mad_zscore_map(values: dict[str, float], direction: int) -> dict[str, float]:
    """MAD winsorization (3 * 1.4826 * MAD) + population Z-score clamped to [-3, +3]."""
    n = len(values)
    if n == 0:
        return {}
    if n == 1:
        return {next(iter(values)): 0.0}

    directed = {k: float(direction) * v for k, v in values.items()}
    v_list = list(directed.values())
    med = _median(v_list)
    mad = _median([abs(x - med) for x in v_list])
    sigma_mad = 1.4826 * mad

    if sigma_mad > 1e-12:
        lo = med - 3.0 * sigma_mad
        hi = med + 3.0 * sigma_mad
        wins = {k: _clamp(v, lo, hi) for k, v in directed.items()}
    else:
        wins = directed

    w_vals = list(wins.values())
    mu = _mean(w_vals)
    sd = _std(w_vals, ddof=0)
    if sd is None or sd <= 1e-12:
        return {k: 0.0 for k in wins}
    return {k: _clamp((v - mu) / sd, -3.0, 3.0) for k, v in wins.items()}


def recompute_factor_composite(
    items: list[dict[str, Any]],
    weights: dict[str, float],
    min_coverage: float = 0.5,
) -> dict[str, Any]:
    """
    Pure slider recomputation function — 100% identical to frontend JS slider logic.
    Each item has: {symbol, market, clusters: {c: {score, z} | None}} (or clusterScores/clusterZ).
    """
    norm_w: dict[str, float] = {}
    for c in FACTOR_CLUSTERS:
        v = _clean_float(weights.get(c)) if isinstance(weights, dict) else None
        norm_w[c] = v if (v is not None and v >= 0.0) else 0.0
    total_w = sum(norm_w.values())
    if total_w > 1e-12:
        norm_w = {c: norm_w[c] / total_w for c in FACTOR_CLUSTERS}

    results: list[dict[str, Any]] = []
    by_market_scores: dict[str, dict[str, float]] = {}

    for it in items:
        sym = str(it.get("symbol") or "")
        mkt = str(it.get("market") or "UNKNOWN").upper()
        clusters = it.get("clusters") if isinstance(it.get("clusters"), dict) else {}
        c_scores_flat = it.get("clusterScores") if isinstance(it.get("clusterScores"), dict) else {}
        c_z_flat = it.get("clusterZ") if isinstance(it.get("clusterZ"), dict) else {}

        num_s = 0.0
        num_z = 0.0
        den_w = 0.0
        avail = 0

        for c in FACTOR_CLUSTERS:
            sc: float | None = None
            zv: float | None = None
            if c in clusters and isinstance(clusters[c], dict):
                sc = _clean_float(clusters[c].get("score"))
                zv = _clean_float(clusters[c].get("z"))
            else:
                sc = _clean_float(c_scores_flat.get(c))
                zv = _clean_float(c_z_flat.get(c))

            if sc is not None:
                avail += 1
                w = norm_w[c]
                if w > 0.0:
                    num_s += w * sc
                    if zv is not None:
                        num_z += w * zv
                    den_w += w

        has_comp = (total_w > 1e-12) and (den_w > 1e-12) and (den_w >= min_coverage - 1e-12)
        comp_score = (num_s / den_w) if has_comp else None
        comp_z = (num_z / den_w) if has_comp else None
        cov = (den_w * 100.0) if total_w > 1e-12 else (avail / float(len(FACTOR_CLUSTERS)) * 100.0)

        rec = {
            "symbol": sym,
            "market": mkt,
            "compositeScore": comp_score,
            "compositeZ": comp_z,
            "coveragePct": cov,
            "withinMarketPctRank": None,
            "withinMarketRank": None,
        }
        results.append(rec)
        if comp_score is not None:
            by_market_scores.setdefault(mkt, {})[sym] = comp_score

    # Within-market percentile rank & ordinal rank
    for mkt, score_map in by_market_scores.items():
        pct_map = _pct_rank_midpoint(score_map)
        sorted_syms = sorted(score_map.keys(), key=lambda s: (-score_map[s], s))
        rank_map = {s: idx + 1 for idx, s in enumerate(sorted_syms)}
        for rec in results:
            if rec["market"] == mkt and rec["symbol"] in pct_map:
                rec["withinMarketPctRank"] = pct_map[rec["symbol"]]
                rec["withinMarketRank"] = rank_map[rec["symbol"]]

    ranked_all = sorted(
        results,
        key=lambda r: (
            r["compositeScore"] is None,
            -(r["compositeScore"] if r["compositeScore"] is not None else -1e9),
            r["symbol"],
        ),
    )
    return {
        "weightsNormalized": norm_w,
        "items": results,
        "rankingsAll": [r["symbol"] for r in ranked_all if r["compositeScore"] is not None],
    }


def calc_factor_scores(
    rows: list[dict[str, Any]],
    settings: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """
    Compute 6-cluster within-market standardized factor scores + sample size gate.
    Enforces marketSampleSize < 15 => backtestEligible = False.
    """
    s_weights = (settings or {}).get("factorWeights") if isinstance(settings, dict) else None
    norm_w = _normalize_weights(s_weights)

    # Group eligible equity rows by market
    by_market: dict[str, list[dict[str, Any]]] = {}
    row_factor_map: dict[str, dict[str, Any]] = {}

    for row in rows:
        sym = str(row.get("symbol") or "")
        asset_type = str(row.get("assetType") or "EQUITY").upper()
        mkt = str(row.get("market") or "UNKNOWN").upper()
        if asset_type in _EQUITY_ASSET_TYPES:
            by_market.setdefault(mkt, []).append(row)
        else:
            row_factor_map[sym] = {
                "eligible": False,
                "reason": f"ASSET_TYPE_{asset_type}_EXCLUDED",
                "market": mkt,
                "marketSampleSize": 0,
                "backtestEligible": False,
                "sampleWarning": None,
                "compositeScore": None,
                "compositeZ": None,
                "withinMarketPctRank": None,
                "withinMarketRank": None,
                "coveragePct": 0.0,
                "clusters": {c: {"z": None, "score": None, "withinMarketPctRank": None, "subCount": 0} for c in FACTOR_CLUSTERS},
            }

    markets_summary: dict[str, Any] = {}
    slider_inputs: list[dict[str, Any]] = []

    for mkt, m_rows in sorted(by_market.items()):
        sample_n = len(m_rows)
        backtest_ok = sample_n >= MIN_MARKET_SAMPLE_FOR_BACKTEST
        sample_warn: str | None = None
        if sample_n < 2:
            sample_warn = "INSUFFICIENT_SAMPLE_LT_2"
        elif not backtest_ok:
            sample_warn = "MARKET_SAMPLE_LT_15_DESCRIPTIVE_ONLY"

        # Compute sub-factor z-scores within market
        cluster_z_per_sym: dict[str, dict[str, float | None]] = {
            str(r["symbol"]): {} for r in m_rows
        }
        cluster_sub_cnt: dict[str, dict[str, int]] = {
            str(r["symbol"]): {} for r in m_rows
        }

        for cluster, sub_specs in _SUB_FACTOR_SPEC.items():
            sub_z_list_by_sym: dict[str, list[float]] = {str(r["symbol"]): [] for r in m_rows}
            for metric, direction, exempt_sectors in sub_specs:
                raw_vals: dict[str, float] = {}
                for r in m_rows:
                    sec = str(r.get("sectorType") or "NON_FINANCIAL").upper()
                    if sec in exempt_sectors:
                        continue
                    v = _extract_raw_subfactor(r, metric)
                    if v is not None:
                        raw_vals[str(r["symbol"])] = v
                z_map = _mad_zscore_map(raw_vals, direction)
                for sym, zv in z_map.items():
                    sub_z_list_by_sym[sym].append(zv)

            for r in m_rows:
                sym = str(r["symbol"])
                zs = sub_z_list_by_sym[sym]
                cluster_sub_cnt[sym][cluster] = len(zs)
                cluster_z_per_sym[sym][cluster] = (_clamp(_mean(zs), -3.0, 3.0) if zs else None)

        # Within-market percentile rank per cluster
        cluster_pct_rank: dict[str, dict[str, float]] = {}
        for cluster in FACTOR_CLUSTERS:
            c_vals = {
                str(r["symbol"]): cluster_z_per_sym[str(r["symbol"])][cluster]
                for r in m_rows
                if cluster_z_per_sym[str(r["symbol"])][cluster] is not None
            }
            cluster_pct_rank[cluster] = _pct_rank_midpoint(c_vals)  # type: ignore[arg-type]

        for r in m_rows:
            sym = str(r["symbol"])
            clusters_obj: dict[str, Any] = {}
            for c in FACTOR_CLUSTERS:
                zv = cluster_z_per_sym[sym][c]
                sc = _clamp(50.0 + (zv / 3.0) * 50.0, 0.0, 100.0) if zv is not None else None
                pr = cluster_pct_rank[c].get(sym)
                clusters_obj[c] = {
                    "z": _rnd(zv, 4),
                    "score": _rnd(sc, 2),
                    "withinMarketPctRank": _rnd(pr, 2),
                    "subCount": cluster_sub_cnt[sym][c],
                }
            row_factor_map[sym] = {
                "eligible": True,
                "reason": None,
                "market": mkt,
                "marketSampleSize": sample_n,
                "sampleGateThreshold": MIN_MARKET_SAMPLE_FOR_BACKTEST,
                "backtestEligible": backtest_ok,
                "sampleWarning": sample_warn,
                "clusters": clusters_obj,
            }
            slider_inputs.append({
                "symbol": sym,
                "market": mkt,
                "clusters": clusters_obj,
            })

        markets_summary[mkt] = {
            "market": mkt,
            "sampleSize": sample_n,
            "sampleGateThreshold": MIN_MARKET_SAMPLE_FOR_BACKTEST,
            "backtestEligible": backtest_ok,
            "sampleWarning": sample_warn,
        }

    # Recompute composite using the exact JS-compatible slider formula
    comp_res = recompute_factor_composite(slider_inputs, norm_w)
    rankings_by_market: dict[str, list[str]] = {}
    for rec in comp_res["items"]:
        sym = rec["symbol"]
        mkt = rec["market"]
        fs = row_factor_map[sym]
        fs["compositeScore"] = _rnd(rec["compositeScore"], 2)
        fs["compositeZ"] = _rnd(rec["compositeZ"], 4)
        fs["withinMarketPctRank"] = _rnd(rec["withinMarketPctRank"], 2)
        fs["withinMarketRank"] = rec["withinMarketRank"]
        fs["coveragePct"] = _rnd(rec["coveragePct"], 1)

    for mkt in markets_summary:
        m_items = [r for r in comp_res["items"] if r["market"] == mkt and r["compositeScore"] is not None]
        m_items.sort(key=lambda r: (-r["compositeScore"], r["symbol"]))
        rankings_by_market[mkt] = [r["symbol"] for r in m_items]
        markets_summary[mkt]["rankings"] = rankings_by_market[mkt]

    factors_summary = {
        "schemaVersion": SCHEMA_VERSION,
        "clusterKeys": list(FACTOR_CLUSTERS),
        "weightsNormalized": {k: _rnd(v, 4) for k, v in norm_w.items()},
        "sampleGateThreshold": MIN_MARKET_SAMPLE_FOR_BACKTEST,
        "markets": markets_summary,
        "rankingsByMarket": rankings_by_market,
        "rankingsAll": comp_res["rankingsAll"],
    }
    return factors_summary, row_factor_map


# =============================================================================
# 5b. Cross-Market Dual-Track Correlation Matrix (weekly26 + daily60)
# =============================================================================

_CORR_TZ_LAG_NOTE = "日频跨市场(CN/HK vs US)存在16小时时区错位，跨市场请优先参考 weekly26 周频主矩阵"


def _extract_sorted_daily_and_weekly_closes(
    bars: list[dict[str, Any]] | None,
) -> tuple[list[str], list[float], list[int], list[float]]:
    """
    Extract deduplicated chronologically-sorted daily (date_str, close) and
    ISO-Monday-aligned weekly (monday_ordinal, week_close) series.
    """
    if not isinstance(bars, list) or not bars:
        return [], [], [], []
    day_map: dict[str, float] = {}
    for b in bars:
        if not isinstance(b, dict):
            continue
        ds = str(b.get("date") or "").strip()[:10]
        c = _clean_float(b.get("close"))
        if len(ds) == 10 and c is not None and c > 0.0:
            day_map[ds] = c
    if not day_map:
        return [], [], [], []

    day_keys = sorted(day_map.keys())
    day_vals = [day_map[d] for d in day_keys]

    wk_map: dict[int, float] = {}
    for ds, c in zip(day_keys, day_vals):
        try:
            d_obj = date(int(ds[0:4]), int(ds[5:7]), int(ds[8:10]))
        except ValueError:
            continue
        mon_ord = d_obj.toordinal() - d_obj.weekday()
        wk_map[mon_ord] = c

    wk_keys = sorted(wk_map.keys())
    wk_vals = [wk_map[w] for w in wk_keys]
    return day_keys, day_vals, wk_keys, wk_vals


def _pearson_corr_aligned_returns(
    keys_a: list[Any],
    vals_a: list[float],
    keys_b: list[Any],
    vals_b: list[float],
    max_rets: int,
    min_rets: int,
) -> float | None:
    """
    Two-pointer reverse alignment collecting up to `max_rets + 1` latest common keys,
    then computing Pearson correlation of aligned simple returns.
    Returns None if fewer than `min_rets` common returns or zero variance.
    """
    need_pts = max_rets + 1
    p = len(keys_a) - 1
    q = len(keys_b) - 1
    ca_rev: list[float] = []
    cb_rev: list[float] = []
    while p >= 0 and q >= 0 and len(ca_rev) < need_pts:
        ka = keys_a[p]
        kb = keys_b[q]
        if ka == kb:
            ca_rev.append(vals_a[p])
            cb_rev.append(vals_b[q])
            p -= 1
            q -= 1
        elif ka > kb:
            p -= 1
        else:
            q -= 1

    m_rets = len(ca_rev) - 1
    if m_rets < min_rets:
        return None

    ca_rev.reverse()
    cb_rev.reverse()
    ra = [ca_rev[i] / ca_rev[i - 1] - 1.0 for i in range(1, len(ca_rev))]
    rb = [cb_rev[i] / cb_rev[i - 1] - 1.0 for i in range(1, len(cb_rev))]

    m = float(m_rets)
    ma = sum(ra) / m
    mb = sum(rb) / m
    cov = 0.0
    va = 0.0
    vb = 0.0
    for xa, xb in zip(ra, rb):
        da = xa - ma
        db = xb - mb
        cov += da * db
        va += da * da
        vb += db * db
    if va <= 1e-15 or vb <= 1e-15:
        return None
    corr = _clamp(cov / math.sqrt(va * vb), -1.0, 1.0)
    return _rnd(corr, 4)


def calc_corr_matrix(
    rows: list[dict[str, Any]],
    klines: dict[str, Any] | None,
    weekly_window: int = 26,
    daily_window: int = 60,
    min_weekly: int = 10,
    min_daily: int = 20,
    high_corr_threshold: float = 0.75,
) -> dict[str, Any]:
    """
    Compute cross-market dual-track correlation matrix (excluding INDEX):
    - `weekly26`: ISO-Monday aligned weekly returns (up to 26 weeks, >= 10 common returns)
    - `daily60`: common trading-day returns (up to 60 days, >= 20 common returns)
    - `highCorrPairs`: pairs with |corr| >= 0.75 (primary basis weekly26, fallback daily60)
    """
    kl_map = klines if isinstance(klines, dict) else {}
    symbols: list[str] = []
    names: dict[str, str] = {}
    markets: dict[str, str] = {}
    seen: set[str] = set()

    for r in rows:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("symbol") or "").strip()
        if not sym or sym in seen:
            continue
        asset_type = str(r.get("assetType") or "EQUITY").upper()
        if asset_type == "INDEX" or sym.startswith("IDX:"):
            continue
        seen.add(sym)
        symbols.append(sym)
        names[sym] = str(r.get("name") or sym)
        markets[sym] = str(r.get("market") or "UNKNOWN").upper()

    n = len(symbols)
    day_keys_list: list[list[str]] = []
    day_vals_list: list[list[float]] = []
    wk_keys_list: list[list[int]] = []
    wk_vals_list: list[list[float]] = []

    for sym in symbols:
        dk, dv, wk, wv = _extract_sorted_daily_and_weekly_closes(kl_map.get(sym))
        day_keys_list.append(dk)
        day_vals_list.append(dv)
        wk_keys_list.append(wk)
        wk_vals_list.append(wv)

    weekly26: list[list[float | None]] = [[None] * n for _ in range(n)]
    daily60: list[list[float | None]] = [[None] * n for _ in range(n)]

    for i in range(n):
        weekly26[i][i] = 1.0 if len(wk_keys_list[i]) >= (min_weekly + 1) else None
        daily60[i][i] = 1.0 if len(day_keys_list[i]) >= (min_daily + 1) else None

    high_corr_pairs: list[dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            wc = _pearson_corr_aligned_returns(
                wk_keys_list[i], wk_vals_list[i],
                wk_keys_list[j], wk_vals_list[j],
                weekly_window, min_weekly,
            )
            dc = _pearson_corr_aligned_returns(
                day_keys_list[i], day_vals_list[i],
                day_keys_list[j], day_vals_list[j],
                daily_window, min_daily,
            )
            weekly26[i][j] = weekly26[j][i] = wc
            daily60[i][j] = daily60[j][i] = dc

            if wc is not None:
                if abs(wc) >= high_corr_threshold:
                    high_corr_pairs.append({
                        "a": symbols[i],
                        "b": symbols[j],
                        "corr": wc,
                        "basis": "weekly26",
                    })
            elif dc is not None and abs(dc) >= high_corr_threshold:
                high_corr_pairs.append({
                    "a": symbols[i],
                    "b": symbols[j],
                    "corr": dc,
                    "basis": "daily60",
                })

    high_corr_pairs.sort(key=lambda item: (-abs(item["corr"]), item["a"], item["b"]))

    return {
        "symbols": symbols,
        "names": names,
        "markets": markets,
        "weekly26": weekly26,
        "daily60": daily60,
        "tzLagNote": _CORR_TZ_LAG_NOTE,
        "highCorrPairs": high_corr_pairs,
    }


# =============================================================================
# 5c. Pure Price/Volume Factor Non-Overlapping Spearman RankIC / ICIR Validation
# =============================================================================

_PIT_EXCLUDED_CATEGORIES: tuple[str, ...] = ("value", "quality", "growth")
_PIT_EXCLUDED_REASON = "仅检验无前视偏差的纯量价历史因子"
_PIT_TESTED_FACTORS: tuple[tuple[str, str], ...] = (
    ("momentum", "60日动量 (ret60d)"),
    ("lowVol", "负20日波动率 (-hv20)"),
    ("priceVol", "负20日反转 (-ret20d)"),
)


def _bisect_right_str(arr: list[str], target: str) -> int:
    lo = 0
    hi = len(arr)
    while lo < hi:
        mid = (lo + hi) // 2
        if target < arr[mid]:
            hi = mid
        else:
            lo = mid + 1
    return lo


def _average_ranks(vals: list[float]) -> list[float]:
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        vi = vals[order[i]]
        while j + 1 < n and vals[order[j + 1]] == vi:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def _spearman_rank_ic(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3 or n != len(ys):
        return None
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = 0.0
    vx = 0.0
    vy = 0.0
    for a, b in zip(rx, ry):
        da = a - mx
        db = b - my
        cov += da * db
        vx += da * da
        vy += db * db
    if vx <= 1e-15 or vy <= 1e-15:
        return None
    return _clamp(cov / math.sqrt(vx * vy), -1.0, 1.0)


def calc_factor_validation(
    rows: list[dict[str, Any]],
    klines: dict[str, Any] | None,
    period_days: int = 20,
    max_periods: int = 24,
) -> dict[str, Any]:
    """
    Honest PIT historical validation for pure price/volume factors (`momentum`, `lowVol`, `priceVol`)
    using non-overlapping 20-trading-day periods and cross-sectional Spearman RankIC / ICIR.
    Explicitly excludes `value`, `quality`, `growth` to avoid look-ahead bias without PIT fundamentals.
    """
    kl_map = klines if isinstance(klines, dict) else {}

    # Prepare tradable universe (excluding INDEX)
    sym_series: list[dict[str, Any]] = []
    date_counts: dict[str, int] = {}
    seen: set[str] = set()

    for r in rows:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("symbol") or "").strip()
        if not sym or sym in seen:
            continue
        asset_type = str(r.get("assetType") or "EQUITY").upper()
        if asset_type == "INDEX" or sym.startswith("IDX:"):
            continue
        seen.add(sym)
        day_keys, day_vals, _, _ = _extract_sorted_daily_and_weekly_closes(kl_map.get(sym))
        if len(day_keys) < (period_days + 21):
            continue
        edays: list[int] = []
        valid_dk: list[str] = []
        valid_dv: list[float] = []
        for ds, cv in zip(day_keys, day_vals):
            try:
                ed = epoch_day(ds)
            except ValueError:
                continue
            edays.append(ed)
            valid_dk.append(ds)
            valid_dv.append(cv)
        if len(valid_dk) < (period_days + 21):
            continue
        lrets = [0.0] + [math.log(valid_dv[t] / valid_dv[t - 1]) for t in range(1, len(valid_dv))]
        for ds in valid_dk:
            date_counts[ds] = date_counts.get(ds, 0) + 1
        sym_series.append({
            "symbol": sym,
            "dates": valid_dk,
            "edays": edays,
            "closes": valid_dv,
            "logRets": lrets,
        })

    # Master trading date grid
    n_pool = len(sym_series)
    min_active = max(1, int(math.ceil(n_pool * 0.25))) if n_pool > 0 else 1
    master_dates = sorted(ds for ds, cnt in date_counts.items() if cnt >= min_active)

    grid_dates: list[str] = []
    if len(master_dates) > period_days:
        idx = len(master_dates) - 1
        while idx >= 0 and len(grid_dates) < (max_periods + 1):
            grid_dates.append(master_dates[idx])
            idx -= period_days
        grid_dates.reverse()

    factor_records: dict[str, list[dict[str, Any]]] = {k: [] for k, _ in _PIT_TESTED_FACTORS}
    factor_raw_ics: dict[str, list[float]] = {k: [] for k, _ in _PIT_TESTED_FACTORS}

    for p_idx in range(len(grid_dates) - 1):
        d0 = grid_dates[p_idx]
        d1 = grid_dates[p_idx + 1]
        ed0 = epoch_day(d0)
        ed1 = epoch_day(d1)

        per_factor_xy: dict[str, tuple[list[float], list[float]]] = {
            k: ([], []) for k, _ in _PIT_TESTED_FACTORS
        }

        for s in sym_series:
            s_dates = s["dates"]
            s_edays = s["edays"]
            s_closes = s["closes"]
            s_lrets = s["logRets"]

            i0 = _bisect_right_str(s_dates, d0) - 1
            i1 = _bisect_right_str(s_dates, d1) - 1
            if i0 < 0 or i1 <= i0:
                continue
            if (ed0 - s_edays[i0]) > 10 or (ed1 - s_edays[i1]) > 10:
                continue

            fwd_ret = s_closes[i1] / s_closes[i0] - 1.0
            if not math.isfinite(fwd_ret):
                continue

            # 1. momentum: 60-day momentum strictly at i0
            if i0 >= 60 and s_closes[i0 - 60] > 1e-12:
                mom_val = s_closes[i0] / s_closes[i0 - 60] - 1.0
                if math.isfinite(mom_val):
                    per_factor_xy["momentum"][0].append(mom_val)
                    per_factor_xy["momentum"][1].append(fwd_ret)

            # 2. lowVol: negative 20-day volatility strictly at i0
            if i0 >= 20:
                sd20 = _std(s_lrets[i0 - 19 : i0 + 1], ddof=1)
                if sd20 is not None and math.isfinite(sd20):
                    per_factor_xy["lowVol"][0].append(-sd20)
                    per_factor_xy["lowVol"][1].append(fwd_ret)

                # 3. priceVol: negative 20-day reversal strictly at i0
                if s_closes[i0 - 20] > 1e-12:
                    rev20 = -(s_closes[i0] / s_closes[i0 - 20] - 1.0)
                    if math.isfinite(rev20):
                        per_factor_xy["priceVol"][0].append(rev20)
                        per_factor_xy["priceVol"][1].append(fwd_ret)

        for fkey, _ in _PIT_TESTED_FACTORS:
            xs, ys = per_factor_xy[fkey]
            if len(xs) >= 3:
                ic = _spearman_rank_ic(xs, ys)
                if ic is not None:
                    factor_raw_ics[fkey].append(ic)
                    factor_records[fkey].append({
                        "startDate": d0,
                        "endDate": d1,
                        "rankIC": _rnd(ic, 4),
                        "sampleSize": len(xs),
                    })

    categories_out: dict[str, Any] = {}
    for fkey, desc in _PIT_TESTED_FACTORS:
        recs = factor_records[fkey]
        p_cnt = len(recs)
        ics = factor_raw_ics[fkey]
        ns = [float(r["sampleSize"]) for r in recs]
        avg_n = _mean(ns) if ns else 0.0
        mean_ic = _mean(ics) if p_cnt >= 1 else None
        ic_sd = _std(ics, ddof=1) if p_cnt >= 2 else None
        icir = (mean_ic / ic_sd) if (mean_ic is not None and ic_sd is not None and ic_sd > 1e-12) else None
        win_rate = (sum(1 for x in ics if x > 0.0) / p_cnt) if p_cnt >= 1 else None
        is_sig = bool(avg_n >= float(MIN_MARKET_SAMPLE_FOR_BACKTEST) and p_cnt >= 6)
        sig_note = (
            "满足最低统计门槛(avgSampleSize>=15且periodsCount>=6)"
            if is_sig
            else "样本量或期数不足(需avgSampleSize>=15且periodsCount>=6)，结果仅供观察参考"
        )
        categories_out[fkey] = {
            "factor": fkey,
            "definition": desc,
            "meanRankIC": _rnd(mean_ic, 4),
            "icStd": _rnd(ic_sd, 4),
            "icir": _rnd(icir, 4),
            "winRate": _rnd(win_rate, 4),
            "periodsCount": p_cnt,
            "avgSampleSize": _rnd(avg_n, 1),
            "isStatisticallySignificant": is_sig,
            "significanceNote": sig_note,
            "periodICs": recs,
        }

    overall_periods = max((c["periodsCount"] for c in categories_out.values()), default=0)
    non_empty_avgs = [c["avgSampleSize"] for c in categories_out.values() if c["periodsCount"] > 0]
    overall_avg_n = _rnd(_mean(non_empty_avgs), 1) if non_empty_avgs else 0.0
    overall_sig = bool(categories_out) and all(c["isStatisticallySignificant"] for c in categories_out.values())

    return {
        "method": "non_overlapping_20d_spearman_rank_ic",
        "periodDays": period_days,
        "maxPeriods": max_periods,
        "excludedCategories": list(_PIT_EXCLUDED_CATEGORIES),
        "excludedReason": _PIT_EXCLUDED_REASON,
        "testedCategories": [k for k, _ in _PIT_TESTED_FACTORS],
        "periodsCount": overall_periods,
        "avgSampleSize": overall_avg_n,
        "minSampleThreshold": MIN_MARKET_SAMPLE_FOR_BACKTEST,
        "minPeriodsThreshold": 6,
        "isStatisticallySignificant": overall_sig,
        "categories": categories_out,
    }


# =============================================================================
# 6. Multi-Market Smart ETF DCA Backtest & Zero-Residual 3-Term FX Attribution
# =============================================================================

def _normalize_dca_series(series: list[Any]) -> tuple[list[str], list[int], list[float]]:
    """Accept [{date, close}, ...] or [[date, close], ...], return sorted (dates, epochDays, closes)."""
    parsed: list[tuple[int, str, float]] = []
    for item in series:
        ds: str | None = None
        c: float | None = None
        if isinstance(item, dict):
            ds = str(item.get("date") or "")[:10]
            c = _clean_float(item.get("close"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            ds = str(item[0] or "")[:10]
            c = _clean_float(item[1])
        if ds and len(ds) == 10 and c is not None and c > 0.0:
            try:
                ed = epoch_day(ds)
                parsed.append((ed, ds, c))
            except ValueError:
                continue

    parsed.sort(key=lambda x: x[0])
    # Deduplicate same date keeping latest
    dedup: list[tuple[int, str, float]] = []
    for row in parsed:
        if dedup and dedup[-1][0] == row[0]:
            dedup[-1] = row
        else:
            dedup.append(row)

    dates = [x[1] for x in dedup]
    edays = [x[0] for x in dedup]
    closes = [x[2] for x in dedup]
    return dates, edays, closes


def _precompute_ma250_peak250(closes: list[float]) -> tuple[list[float | None], list[float | None]]:
    n = len(closes)
    ma250: list[float | None] = [None] * n
    peak250: list[float | None] = [None] * n
    if n == 0:
        return ma250, peak250

    for i in range(n):
        if i >= 249:
            ma250[i] = sum(closes[i - 249 : i + 1]) / 250.0
        if i >= 19:
            w_start = max(0, i - 249)
            peak250[i] = max(closes[w_start : i + 1])

    return ma250, peak250


def _ma_deviation_mult(prev_c: float | None, prev_ma250: float | None) -> float:
    if prev_c is None or prev_ma250 is None or prev_ma250 <= 1e-12:
        return 1.0
    dev = (prev_c / prev_ma250 - 1.0) * 100.0
    if dev <= -20.0:
        return 2.0
    if dev <= -10.0:
        return 1.5
    if dev <= 0.0:
        return 1.2
    if dev <= 10.0:
        return 1.0
    if dev <= 20.0:
        return 0.7
    return 0.4


def _drawdown_mult(prev_c: float | None, prev_peak250: float | None) -> float:
    if prev_c is None or prev_peak250 is None or prev_peak250 <= 1e-12:
        return 1.0
    dd = (prev_c / prev_peak250 - 1.0) * 100.0
    if dd <= -30.0:
        return 2.0
    if dd <= -20.0:
        return 1.6
    if dd <= -10.0:
        return 1.3
    if dd <= -5.0:
        return 1.1
    return 1.0


def _dca_bucket_key(date_str: str, eday: int, frequency: str) -> str | int:
    freq = (frequency or "monthly").lower()
    if freq == "weekly":
        return (eday - 4) // 7
    if freq == "biweekly":
        return (eday - 4) // 14
    return date_str[:7]


def _solve_xirr(cashflows: list[tuple[int, float]]) -> float | None:
    """
    Solve annualized XIRR (returns percentage points r * 100).
    cashflows: [(epochDay, amount), ...] with negative outflows & positive terminal value.
    Returns None if span < 30 days or invalid cashflows.
    """
    if len(cashflows) < 2:
        return None
    d0 = cashflows[0][0]
    d_end = cashflows[-1][0]
    span_days = d_end - d0
    if span_days < 30:
        return None

    has_neg = any(cf < 0.0 for _, cf in cashflows)
    has_pos = any(cf > 0.0 for _, cf in cashflows)
    if not (has_neg and has_pos):
        return None

    exps = [(d - d0) / 365.0 for d, _ in cashflows]
    cfs = [cf for _, cf in cashflows]

    def _npv(r: float) -> float:
        base = 1.0 + r
        if base <= 0.0:
            return float("inf")
        total = 0.0
        for cf, t in zip(cfs, exps):
            total += cf / (base ** t)
        return total

    def _dnpv(r: float) -> float:
        base = 1.0 + r
        if base <= 0.0:
            return float("inf")
        total = 0.0
        for cf, t in zip(cfs, exps):
            if t != 0.0:
                total -= cf * t / (base ** (t + 1.0))
        return total

    # 1. Try Newton-Raphson
    r = 0.10
    for _ in range(50):
        f_val = _npv(r)
        if not math.isfinite(f_val):
            break
        if abs(f_val) < 1e-9:
            return r * 100.0
        df_val = _dnpv(r)
        if not math.isfinite(df_val) or abs(df_val) < 1e-14:
            break
        step = f_val / df_val
        nxt = r - step
        if nxt <= -0.9999 or nxt > 1e5 or not math.isfinite(nxt):
            break
        r = nxt
        if abs(step) < 1e-10 and abs(_npv(r)) < 1e-6:
            return r * 100.0

    # 2. Guaranteed Bisection fallback
    lo = -0.9999
    hi = 10.0
    f_lo = _npv(lo)
    f_hi = _npv(hi)
    while f_lo * f_hi > 0.0 and hi < 1e6:
        hi *= 2.0
        f_hi = _npv(hi)
    if f_lo * f_hi > 0.0:
        return None

    for _ in range(120):
        mid = 0.5 * (lo + hi)
        f_mid = _npv(mid)
        if abs(f_mid) < 1e-10 or (hi - lo) < 1e-12:
            return mid * 100.0
        if f_lo * f_mid <= 0.0:
            hi = mid
            f_hi = f_mid
        else:
            lo = mid
            f_lo = f_mid
    return 0.5 * (lo + hi) * 100.0


def _finalize_dca_metrics(
    strategy: str,
    frequency: str,
    years: float | int | None,
    fee_rate: float,
    dates_w: list[str],
    edays_w: list[int],
    closes_w: list[float],
    cashflows: list[tuple[int, float]],
    nav_series: list[float],
    mult_series: list[float],
    invested: float,
    shares: float,
    total_fee: float,
    buy_count: int,
    trades: list[dict[str, Any]],
) -> dict[str, Any]:
    final_val = shares * closes_w[-1]
    profit = final_val - invested
    ret_pct = (profit / invested * 100.0) if invested > 1e-12 else 0.0
    avg_cost = (invested / shares) if shares > 1e-12 else None

    cf_all = list(cashflows) + [(edays_w[-1], final_val)]
    xirr_pct = _solve_xirr(cf_all)

    nav_end = nav_series[-1]
    twrr_pct = (nav_end - 1.0) * 100.0

    # MaxDD on TWRR NAV curve
    nav_peak = nav_series[0]
    max_dd_twrr = 0.0
    for nv in nav_series:
        if nv > nav_peak:
            nav_peak = nv
        if nav_peak > 1e-15:
            dd = (nv / nav_peak - 1.0) * 100.0
            if dd < max_dd_twrr:
                max_dd_twrr = dd

    # MaxDD on Account value/invested multiple curve
    m_peak = mult_series[0]
    max_dd_acct = 0.0
    for mv in mult_series:
        if mv > m_peak:
            m_peak = mv
        if m_peak > 1e-15:
            dd = (mv / m_peak - 1.0) * 100.0
            if dd < max_dd_acct:
                max_dd_acct = dd

    span_days = edays_w[-1] - edays_w[0]
    twrr_ann_pct: float | None = None
    if span_days >= 30 and nav_end > 0.0:
        twrr_ann_pct = ((nav_end ** (365.0 / span_days)) - 1.0) * 100.0

    daily_r = [
        nav_series[i] / nav_series[i - 1] - 1.0
        for i in range(1, len(nav_series))
        if nav_series[i - 1] > 1e-15
    ]
    sharpe: float | None = None
    if len(daily_r) >= 20:
        sd = _std(daily_r, ddof=1)
        if sd is not None and sd > 1e-12:
            sharpe = (_mean(daily_r) * 252.0 - 0.02) / (sd * math.sqrt(252.0))

    calmar: float | None = None
    if twrr_ann_pct is not None and max_dd_twrr < -1e-9:
        calmar = twrr_ann_pct / abs(max_dd_twrr)

    return {
        "strategy": strategy,
        "frequency": frequency,
        "years": years,
        "feeRate": fee_rate,
        "startDate": dates_w[0],
        "endDate": dates_w[-1],
        "spanDays": span_days,
        "tradingDays": len(dates_w),
        "buyCount": buy_count,
        "invested": _rnd(invested, 4),
        "finalValue": _rnd(final_val, 4),
        "profit": _rnd(profit, 4),
        "returnPct": _rnd(ret_pct, 4),
        "xirrPct": _rnd(xirr_pct, 4),
        "twrrPct": _rnd(twrr_pct, 4),
        "twrrAnnPct": _rnd(twrr_ann_pct, 4),
        "maxDD_TWRR": _rnd(max_dd_twrr, 4),
        "maxDD_Account": _rnd(max_dd_acct, 4),
        "sharpe": _rnd(sharpe, 4),
        "calmar": _rnd(calmar, 4),
        "shares": _rnd(shares, 6),
        "avgCost": _rnd(avg_cost, 4),
        "lastClose": _rnd(closes_w[-1], 4),
        "totalFee": _rnd(total_fee, 4),
        "trades": trades,
    }


def run_dca_backtest(
    series: list[Any],
    amount: float,
    frequency: str = "monthly",
    years: float | int | None = 3,
    strategy: str = "fixed_dca",
    fee_rate: float = 0.0003,
) -> dict[str, Any]:
    """
    Multi-market Smart ETF DCA backtest (fixed_dca | ma_deviation | drawdown).
    Precomputes MA250 & peak250 on FULL series before slicing lookback window.
    Strictly uses t-1 values for multiplier (zero look-ahead bias).
    """
    dates, edays, closes = _normalize_dca_series(series)
    n = len(closes)
    if n == 0 or amount <= 0.0:
        return {
            "strategy": strategy,
            "frequency": frequency,
            "years": years,
            "feeRate": fee_rate,
            "startDate": None,
            "endDate": None,
            "spanDays": 0,
            "tradingDays": 0,
            "buyCount": 0,
            "invested": 0.0,
            "finalValue": 0.0,
            "profit": 0.0,
            "returnPct": None,
            "xirrPct": None,
            "twrrPct": None,
            "twrrAnnPct": None,
            "maxDD_TWRR": None,
            "maxDD_Account": None,
            "sharpe": None,
            "calmar": None,
            "shares": 0.0,
            "avgCost": None,
            "lastClose": None,
            "totalFee": 0.0,
            "trades": [],
        }

    ma250, peak250 = _precompute_ma250_peak250(closes)

    end_eday = edays[-1]
    if years is None or years <= 0:
        start_idx = 0
    else:
        cutoff = end_eday - _round_half_up(float(years) * 365.25)
        start_idx = 0
        for i, ed in enumerate(edays):
            if ed >= cutoff:
                start_idx = i
                break

    strat = (strategy or "fixed_dca").lower()
    freq = (frequency or "monthly").lower()
    fee_r = max(0.0, float(fee_rate))

    shares = 0.0
    invested = 0.0
    total_fee = 0.0
    buy_count = 0
    last_bucket: str | int | None = None
    cashflows: list[tuple[int, float]] = []
    trades: list[dict[str, Any]] = []

    nav = 1.0
    prev_val = 0.0
    nav_series: list[float] = []
    mult_series: list[float] = []

    for full_i in range(start_idx, n):
        ds = dates[full_i]
        ed = edays[full_i]
        c = closes[full_i]
        bkey = _dca_bucket_key(ds, ed, freq)

        cf_today = 0.0
        if bkey != last_bucket:
            last_bucket = bkey
            if full_i == 0:
                mult = 1.0
            elif strat == "ma_deviation":
                mult = _ma_deviation_mult(closes[full_i - 1], ma250[full_i - 1])
            elif strat == "drawdown":
                mult = _drawdown_mult(closes[full_i - 1], peak250[full_i - 1])
            else:
                mult = 1.0

            gross = amount * mult
            fee = gross * fee_r
            net = gross - fee
            bought = net / c
            shares += bought
            invested += gross
            total_fee += fee
            buy_count += 1
            cf_today = gross
            cashflows.append((ed, -gross))
            trades.append({
                "date": ds,
                "close": _rnd(c, 4),
                "multiplier": mult,
                "gross": _rnd(gross, 4),
                "fee": _rnd(fee, 4),
                "shares": _rnd(bought, 6),
            })

        cur_val = shares * c
        denom = prev_val + cf_today
        if denom > 1e-15:
            nav = nav * (cur_val / denom)
        nav_series.append(nav)
        mult_series.append((cur_val / invested) if invested > 1e-15 else 1.0)
        prev_val = cur_val

    return _finalize_dca_metrics(
        strategy=strat,
        frequency=freq,
        years=years,
        fee_rate=fee_r,
        dates_w=dates[start_idx:],
        edays_w=edays[start_idx:],
        closes_w=closes[start_idx:],
        cashflows=cashflows,
        nav_series=nav_series,
        mult_series=mult_series,
        invested=invested,
        shares=shares,
        total_fee=total_fee,
        buy_count=buy_count,
        trades=trades,
    )


def run_lump_sum(
    series: list[Any],
    total_amount: float,
    years: float | int | None = 3,
    fee_rate: float = 0.0003,
) -> dict[str, Any]:
    """Lump-sum benchmark investing 100% of total_amount on day 0 of the lookback window."""
    dates, edays, closes = _normalize_dca_series(series)
    n = len(closes)
    if n == 0 or total_amount <= 0.0:
        return run_dca_backtest([], 0.0, frequency="lump_sum", years=years, strategy="lump_sum", fee_rate=fee_rate)

    end_eday = edays[-1]
    if years is None or years <= 0:
        start_idx = 0
    else:
        cutoff = end_eday - _round_half_up(float(years) * 365.25)
        start_idx = 0
        for i, ed in enumerate(edays):
            if ed >= cutoff:
                start_idx = i
                break

    fee_r = max(0.0, float(fee_rate))
    gross = float(total_amount)
    fee = gross * fee_r
    net = gross - fee
    c0 = closes[start_idx]
    shares = net / c0
    invested = gross
    cashflows = [(edays[start_idx], -gross)]
    trades = [{
        "date": dates[start_idx],
        "close": _rnd(c0, 4),
        "multiplier": 1.0,
        "gross": _rnd(gross, 4),
        "fee": _rnd(fee, 4),
        "shares": _rnd(shares, 6),
    }]

    nav = 1.0
    prev_val = 0.0
    nav_series: list[float] = []
    mult_series: list[float] = []
    for k, full_i in enumerate(range(start_idx, n)):
        c = closes[full_i]
        cur_val = shares * c
        cf_today = gross if k == 0 else 0.0
        denom = prev_val + cf_today
        if denom > 1e-15:
            nav = nav * (cur_val / denom)
        nav_series.append(nav)
        mult_series.append(cur_val / invested)
        prev_val = cur_val

    return _finalize_dca_metrics(
        strategy="lump_sum",
        frequency="lump_sum",
        years=years,
        fee_rate=fee_r,
        dates_w=dates[start_idx:],
        edays_w=edays[start_idx:],
        closes_w=closes[start_idx:],
        cashflows=cashflows,
        nav_series=nav_series,
        mult_series=mult_series,
        invested=invested,
        shares=shares,
        total_fee=fee,
        buy_count=1,
        trades=trades,
    )


def calc_fx_attribution(
    start_price: float,
    end_price: float,
    start_fx: float,
    end_fx: float,
    quantity: float = 1.0,
) -> dict[str, float | None]:
    """
    Exact zero-residual 3-term FX attribution (return % AND monetary base PnL).
    Identity:
      R_total = r_asset + r_fx + r_asset * r_fx
      PnL_total = Q*(P1-P0)*FX0 + Q*P0*(FX1-FX0) + Q*(P1-P0)*(FX1-FX0)
    Residual strictly < 1e-12.
    """
    p0 = _clean_float(start_price)
    p1 = _clean_float(end_price)
    f0 = _clean_float(start_fx)
    f1 = _clean_float(end_fx)
    q = _clean_float(quantity)
    if p0 is None or p1 is None or f0 is None or f1 is None or q is None or p0 <= 0.0 or f0 <= 0.0:
        return {
            "assetReturnPct": None,
            "fxReturnPct": None,
            "crossTermPct": None,
            "totalReturnPct": None,
            "returnResidualPct": None,
            "assetPnlBase": None,
            "fxPnlBase": None,
            "crossPnlBase": None,
            "totalPnlBase": None,
            "pnlResidualBase": None,
        }

    r_asset = p1 / p0 - 1.0
    r_fx = f1 / f0 - 1.0
    r_cross = r_asset * r_fx
    r_total = (p1 * f1) / (p0 * f0) - 1.0
    ret_residual = (r_total - (r_asset + r_fx + r_cross)) * 100.0

    asset_pnl = q * (p1 - p0) * f0
    fx_pnl = q * p0 * (f1 - f0)
    cross_pnl = q * (p1 - p0) * (f1 - f0)
    total_pnl = q * (p1 * f1 - p0 * f0)
    pnl_residual = total_pnl - (asset_pnl + fx_pnl + cross_pnl)

    return {
        "assetReturnPct": r_asset * 100.0,
        "fxReturnPct": r_fx * 100.0,
        "crossTermPct": r_cross * 100.0,
        "totalReturnPct": r_total * 100.0,
        "returnResidualPct": ret_residual,
        "assetPnlBase": asset_pnl,
        "fxPnlBase": fx_pnl,
        "crossPnlBase": cross_pnl,
        "totalPnlBase": total_pnl,
        "pnlResidualBase": pnl_residual,
    }


def _enrich_dca_snapshots(board_out: dict[str, Any], settings: dict[str, Any] | None) -> dict[str, Any]:
    dca_in = board_out.get("dca") if isinstance(board_out.get("dca"), dict) else {}
    dca_out = dict(dca_in)
    candidates = list(dca_in.get("candidates") or [])
    default_sym = dca_in.get("defaultSymbol") or (candidates[0] if candidates else None)
    if default_sym and default_sym not in candidates:
        candidates.insert(0, default_sym)

    klines = board_out.get("klines") if isinstance(board_out.get("klines"), dict) else {}
    dca_series = dca_in.get("series") if isinstance(dca_in.get("series"), dict) else {}
    dca_cfg = (settings or {}).get("dcaDefaults") if isinstance(settings, dict) else {}
    amount = _clean_float((dca_cfg or {}).get("amount")) or 1000.0
    years = _clean_float((dca_cfg or {}).get("years")) or 3
    freq = str((dca_cfg or {}).get("frequency") or "monthly")
    fee_rate = _clean_float((dca_cfg or {}).get("feeRate"))
    if fee_rate is None:
        fee_rate = 0.0003

    snapshots: dict[str, Any] = {}
    for sym in candidates:
        bars = dca_series.get(sym) or klines.get(sym)
        if not isinstance(bars, list) or len(bars) < 2:
            continue
        dates, _, closes = _normalize_dca_series(bars)
        if not closes:
            continue
        ma250, peak250 = _precompute_ma250_peak250(closes)
        last_c = closes[-1]
        last_ma250 = ma250[-1]
        last_pk250 = peak250[-1]
        cur_ma_bias = _rnd((last_c / last_ma250 - 1.0) * 100.0, 2) if (last_ma250 and last_ma250 > 0) else None
        cur_dd250 = _rnd((last_c / last_pk250 - 1.0) * 100.0, 2) if (last_pk250 and last_pk250 > 0) else None

        fixed_res = run_dca_backtest(bars, amount, freq, years, "fixed_dca", fee_rate)
        ma_res = run_dca_backtest(bars, amount, freq, years, "ma_deviation", fee_rate)
        dd_res = run_dca_backtest(bars, amount, freq, years, "drawdown", fee_rate)
        ls_res = run_lump_sum(bars, fixed_res["invested"] or amount, years, fee_rate)

        # Strip trade lists from summary snapshots to keep board JSON compact
        def _compact(res: dict[str, Any]) -> dict[str, Any]:
            c = dict(res)
            c.pop("trades", None)
            return c

        snapshots[sym] = {
            "symbol": sym,
            "asOfDate": dates[-1],
            "lastClose": _rnd(last_c, 4),
            "ma250": _rnd(last_ma250, 4),
            "peak250": _rnd(last_pk250, 4),
            "currentMa250BiasPct": cur_ma_bias,
            "currentDrawdown250Pct": cur_dd250,
            "suggestedMaDevMult": _ma_deviation_mult(last_c, last_ma250),
            "suggestedDrawdownMult": _drawdown_mult(last_c, last_pk250),
            "fixed_dca": _compact(fixed_res),
            "ma_deviation": _compact(ma_res),
            "drawdown": _compact(dd_res),
            "lump_sum": _compact(ls_res),
        }

    dca_out["defaultSymbol"] = default_sym
    dca_out["candidates"] = candidates
    dca_out["snapshots"] = snapshots
    return dca_out


# =============================================================================
# 7. Cross-Currency Portfolio Diagnostics + extendedHoursOverlay + prevMatrix FX
# =============================================================================

def _parse_cash_map(cash_raw: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    if isinstance(cash_raw, dict):
        for k, v in cash_raw.items():
            ccy = _norm_currency(str(k))
            amt = _clean_float(v)
            if ccy and amt is not None:
                out[ccy] = out.get(ccy, 0.0) + amt
    elif isinstance(cash_raw, list):
        for item in cash_raw:
            if not isinstance(item, dict):
                continue
            ccy = _norm_currency(item.get("currency"))
            amt = _clean_float(item.get("amount"))
            if ccy and amt is not None:
                out[ccy] = out.get(ccy, 0.0) + amt
    return out


def calc_portfolio_diagnostics(
    portfolio: dict[str, Any] | None,
    rows_by_symbol: dict[str, dict[str, Any]],
    fx_rates: dict[str, Any] | None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """
    Cross-currency portfolio valuation & diagnostics:
    - Regular-session quote.price for primary PnL/NAV/exposure/HHI
    - Isolated extendedHoursOverlay for US PRE/POST quotes
    - Exact 3-term zero-residual daily FX attribution via fxRates.prevMatrix vs matrix
    """
    if portfolio is None:
        return None
    if not isinstance(portfolio, dict):
        return None

    base_ccy = (
        _norm_currency(portfolio.get("baseCurrency"))
        or _norm_currency((settings or {}).get("baseCurrency") if isinstance(settings, dict) else None)
        or "CNY"
    )
    risk_cfg = dict(DEFAULT_RISK_THRESHOLDS)
    if isinstance(settings, dict) and isinstance(settings.get("riskThresholds"), dict):
        for k, v in settings["riskThresholds"].items():
            fv = _clean_float(v)
            if fv is not None:
                risk_cfg[k] = fv

    has_prev_matrix = isinstance(fx_rates, dict) and isinstance(fx_rates.get("prevMatrix"), dict) and bool(fx_rates.get("prevMatrix"))

    # 1. Cash holdings & daily cash FX attribution
    cash_map = _parse_cash_map(portfolio.get("cash"))
    cash_items: list[dict[str, Any]] = []
    total_cash_base = 0.0
    total_cash_fx_pnl_base = 0.0
    by_currency: dict[str, dict[str, float]] = {}

    for ccy, amt in sorted(cash_map.items()):
        fx_now = _get_fx_rate(fx_rates, ccy, base_ccy, use_prev=False) or (1.0 if ccy == base_ccy else None)
        fx_prev = _get_fx_rate(fx_rates, ccy, base_ccy, use_prev=True) if has_prev_matrix else fx_now
        if fx_prev is None:
            fx_prev = fx_now
        val_base = (amt * fx_now) if fx_now is not None else 0.0
        cash_fx_pnl = (amt * (fx_now - fx_prev)) if (fx_now is not None and fx_prev is not None) else 0.0
        total_cash_base += val_base
        total_cash_fx_pnl_base += cash_fx_pnl
        cash_items.append({
            "currency": ccy,
            "amount": _rnd(amt, 2),
            "fxToBase": _rnd(fx_now, 6),
            "valueBase": _rnd(val_base, 2),
            "dayFxPnlBase": _rnd(cash_fx_pnl, 2),
        })
        bucket = by_currency.setdefault(ccy, {"cashBase": 0.0, "equityBase": 0.0, "valueBase": 0.0})
        bucket["cashBase"] += val_base
        bucket["valueBase"] += val_base

    # 2. Positions (Regular-session primary valuation)
    raw_positions = portfolio.get("positions") if isinstance(portfolio.get("positions"), list) else []
    pos_items: list[dict[str, Any]] = []
    ext_positions: list[dict[str, Any]] = []

    total_mv_base = 0.0
    total_cost_base = 0.0
    total_unrealized_base = 0.0
    total_realized_base = 0.0
    total_day_pnl_base = 0.0
    total_day_asset_pnl_base = 0.0
    total_day_fx_pnl_base = 0.0
    total_day_cross_pnl_base = 0.0
    total_prev_mv_base = 0.0
    total_ext_delta_base = 0.0

    by_market: dict[str, dict[str, Any]] = {}
    by_asset: dict[str, dict[str, Any]] = {}
    by_industry: dict[str, dict[str, Any]] = {}

    for raw_p in raw_positions:
        if not isinstance(raw_p, dict):
            continue
        sym = str(raw_p.get("symbol") or "").strip()
        if not sym:
            continue
        shares = _clean_float(raw_p.get("shares"))
        if shares is None:
            shares = _clean_float(raw_p.get("quantity"))
        if shares is None:
            shares = _clean_float(raw_p.get("qty"))
        if shares is None or shares <= 0.0:
            continue

        avg_cost = _clean_float(raw_p.get("avgCost"))
        if avg_cost is None:
            avg_cost = _clean_float(raw_p.get("costPrice"))
        if avg_cost is None:
            avg_cost = _clean_float(raw_p.get("cost"))

        row = rows_by_symbol.get(sym, {})
        quote = row.get("quote") if isinstance(row.get("quote"), dict) else {}
        ccy = _norm_currency(raw_p.get("currency") or quote.get("currency") or row.get("currency")) or base_ccy
        mkt = str(raw_p.get("market") or row.get("market") or "UNKNOWN").upper()
        asset_type = str(row.get("assetType") or "EQUITY").upper()
        industry = str(row.get("industry") or "未分类")
        name = str(row.get("name") or raw_p.get("name") or sym)
        board_lot = int(quote.get("boardLot") or (100 if mkt in ("CN", "HK") else 1))

        price = _clean_float(quote.get("price"))
        prev_close = _clean_float(quote.get("prevClose"))
        if prev_close is None:
            prev_close = price

        fx_now = _get_fx_rate(fx_rates, ccy, base_ccy, use_prev=False)
        fx_prev = _get_fx_rate(fx_rates, ccy, base_ccy, use_prev=True) if has_prev_matrix else fx_now
        if fx_prev is None:
            fx_prev = fx_now

        cost_fx = _clean_float(raw_p.get("costFxRate")) or fx_now

        mv_native = (shares * price) if price is not None else None
        mv_base = (mv_native * fx_now) if (mv_native is not None and fx_now is not None) else None

        cost_native = (shares * avg_cost) if avg_cost is not None else None
        cost_base = (cost_native * cost_fx) if (cost_native is not None and cost_fx is not None) else None

        unreal_native = (mv_native - cost_native) if (mv_native is not None and cost_native is not None) else None
        unreal_base = (mv_base - cost_base) if (mv_base is not None and cost_base is not None) else None
        unreal_pct = ((price / avg_cost - 1.0) * 100.0) if (price is not None and avg_cost is not None and avg_cost > 1e-12) else None

        # Exact 3-term daily FX attribution
        day_attr = calc_fx_attribution(prev_close, price, fx_prev, fx_now, shares) if (
            prev_close is not None and price is not None and fx_prev is not None and fx_now is not None
        ) else None

        day_pnl_base = day_attr["totalPnlBase"] if day_attr else None
        day_asset_base = day_attr["assetPnlBase"] if day_attr else None
        day_fx_base = day_attr["fxPnlBase"] if day_attr else None
        day_cross_base = day_attr["crossPnlBase"] if day_attr else None
        day_pnl_native = (shares * (price - prev_close)) if (price is not None and prev_close is not None) else None
        day_pct = ((price / prev_close - 1.0) * 100.0) if (price is not None and prev_close is not None and prev_close > 1e-12) else None

        realized_native = _clean_float(raw_p.get("realizedPnl")) or 0.0
        realized_base = (realized_native * fx_now) if fx_now is not None else 0.0

        if mv_base is not None:
            total_mv_base += mv_base
            c_bkt = by_currency.setdefault(ccy, {"cashBase": 0.0, "equityBase": 0.0, "valueBase": 0.0})
            c_bkt["equityBase"] += mv_base
            c_bkt["valueBase"] += mv_base

            m_bkt = by_market.setdefault(mkt, {"valueBase": 0.0, "count": 0})
            m_bkt["valueBase"] += mv_base
            m_bkt["count"] += 1

            a_bkt = by_asset.setdefault(asset_type, {"valueBase": 0.0, "count": 0})
            a_bkt["valueBase"] += mv_base
            a_bkt["count"] += 1

            i_bkt = by_industry.setdefault(industry, {"valueBase": 0.0, "count": 0})
            i_bkt["valueBase"] += mv_base
            i_bkt["count"] += 1

        if cost_base is not None:
            total_cost_base += cost_base
        if unreal_base is not None:
            total_unrealized_base += unreal_base
        total_realized_base += realized_base
        if day_pnl_base is not None:
            total_day_pnl_base += day_pnl_base
            total_day_asset_pnl_base += (day_asset_base or 0.0)
            total_day_fx_pnl_base += (day_fx_base or 0.0)
            total_day_cross_pnl_base += (day_cross_base or 0.0)
        if prev_close is not None and fx_prev is not None:
            total_prev_mv_base += shares * prev_close * fx_prev

        # Extended Hours Overlay (strictly isolated from regular-session valuation!)
        ext_q = quote.get("extendedHours")
        if isinstance(ext_q, dict) and price is not None and fx_now is not None:
            ext_p = _clean_float(ext_q.get("price"))
            if ext_p is not None and ext_p > 0.0:
                ext_mv_native = shares * ext_p
                ext_mv_base = ext_mv_native * fx_now
                ext_delta_native = shares * (ext_p - price)
                ext_delta_base = ext_delta_native * fx_now
                ext_delta_pct = (ext_p / price - 1.0) * 100.0 if price > 1e-12 else None
                total_ext_delta_base += ext_delta_base
                ext_positions.append({
                    "symbol": sym,
                    "name": name,
                    "session": ext_q.get("session"),
                    "regularPrice": _rnd(price, 4),
                    "extendedPrice": _rnd(ext_p, 4),
                    "extMarketValueNative": _rnd(ext_mv_native, 2),
                    "extMarketValueBase": _rnd(ext_mv_base, 2),
                    "extDeltaNative": _rnd(ext_delta_native, 2),
                    "extDeltaBase": _rnd(ext_delta_base, 2),
                    "extDeltaPct": _rnd(ext_delta_pct, 2),
                    "time": ext_q.get("time"),
                    "source": ext_q.get("source"),
                })

        pos_items.append({
            "symbol": sym,
            "name": name,
            "market": mkt,
            "assetType": asset_type,
            "industry": industry,
            "currency": ccy,
            "boardLot": board_lot,
            "shares": shares,
            "avgCost": _rnd(avg_cost, 4),
            "price": _rnd(price, 4),
            "prevClose": _rnd(prev_close, 4),
            "fxToBase": _rnd(fx_now, 6),
            "prevFxToBase": _rnd(fx_prev, 6),
            "marketValueNative": _rnd(mv_native, 2),
            "marketValueBase": _rnd(mv_base, 2),
            "costNative": _rnd(cost_native, 2),
            "costBase": _rnd(cost_base, 2),
            "unrealizedPnlNative": _rnd(unreal_native, 2),
            "unrealizedPnlBase": _rnd(unreal_base, 2),
            "unrealizedPnlPct": _rnd(unreal_pct, 2),
            "totalPnlBase": _rnd(unreal_base, 2),
            "totalPnlPct": _rnd(unreal_pct, 2),
            "realizedPnlBase": _rnd(realized_base, 2),
            "dayPnlNative": _rnd(day_pnl_native, 2),
            "dayPnlPct": _rnd(day_pct, 2),
            "dayPnlBase": _rnd(day_pnl_base, 2),
            "dayPnlTotalBase": _rnd(day_pnl_base, 2),
            "dayPnlAssetBase": _rnd(day_asset_base, 2),
            "dayPnlFxBase": _rnd(day_fx_base, 2),
            "dayPnlCrossBase": _rnd(day_cross_base, 2),
            "weightPct": None,
            "weightEquityPct": None,
            "weightTotalPct": None,
            "targetWeightPct": _clean_float(raw_p.get("targetWeightPct")),
            "account": raw_p.get("account"),
            "note": raw_p.get("note"),
        })

    # Include realized PnL from transactions if recorded at transaction level
    txs = portfolio.get("transactions") if isinstance(portfolio.get("transactions"), list) else []
    tx_realized = 0.0
    for tx in txs:
        if isinstance(tx, dict):
            rp = _clean_float(tx.get("realizedPnlBase"))
            if rp is not None:
                tx_realized += rp
    if total_realized_base == 0.0 and tx_realized != 0.0:
        total_realized_base = tx_realized

    total_assets_base = total_mv_base + total_cash_base
    invested_ratio = (total_mv_base / total_assets_base * 100.0) if total_assets_base > 1e-12 else 0.0
    total_unreal_pct = (total_unrealized_base / total_cost_base * 100.0) if total_cost_base > 1e-12 else None

    total_day_with_cash = total_day_pnl_base + total_cash_fx_pnl_base
    prev_total_assets = total_prev_mv_base + (total_cash_base - total_cash_fx_pnl_base)
    day_ret_pct = (total_day_with_cash / prev_total_assets * 100.0) if prev_total_assets > 1e-12 else None

    # Sort positions by marketValueBase desc & compute weights + concentration + HHI
    pos_items.sort(key=lambda p: -(p["marketValueBase"] or 0.0))
    equity_weights: list[float] = []
    total_weights: list[float] = []
    rebalance: list[dict[str, Any]] = []

    for p in pos_items:
        mvb = p["marketValueBase"] or 0.0
        w_eq = (mvb / total_mv_base * 100.0) if total_mv_base > 1e-12 else 0.0
        w_tot = (mvb / total_assets_base * 100.0) if total_assets_base > 1e-12 else 0.0
        p["weightPct"] = _rnd(w_eq, 2)
        p["weightEquityPct"] = _rnd(w_eq, 2)
        p["weightTotalPct"] = _rnd(w_tot, 2)
        equity_weights.append(w_eq)
        total_weights.append(w_tot)

        tgt = p.get("targetWeightPct")
        if tgt is not None and total_assets_base > 1e-12 and p["price"] and p["fxToBase"]:
            delta_base = (tgt / 100.0) * total_assets_base - mvb
            unit_base = p["price"] * p["fxToBase"]
            raw_sh = delta_base / unit_base if unit_base > 1e-12 else 0.0
            lot = max(1, int(p["boardLot"]))
            lot_sh = int(round(raw_sh / lot) * lot)
            rebalance.append({
                "symbol": p["symbol"],
                "currentWeightPct": p["weightTotalPct"],
                "targetWeightPct": _rnd(tgt, 2),
                "deltaBase": _rnd(delta_base, 2),
                "suggestedShares": lot_sh,
                "action": "BUY" if lot_sh > 0 else ("SELL" if lot_sh < 0 else "HOLD"),
            })

    hhi_eq = sum(w * w for w in equity_weights)
    hhi_tot = sum(w * w for w in total_weights)
    eff_n = (10000.0 / hhi_eq) if hhi_eq > 1e-12 else 0.0

    top1_sym = pos_items[0]["symbol"] if pos_items else None
    top1_w = equity_weights[0] if equity_weights else 0.0
    top3_w = sum(equity_weights[:3])
    top5_w = sum(equity_weights[:5])

    # Format exposures with percentages
    exp_currency: dict[str, Any] = {}
    for ccy, b in sorted(by_currency.items()):
        w_pct = (b["valueBase"] / total_assets_base * 100.0) if total_assets_base > 1e-12 else 0.0
        exp_currency[ccy] = {
            "cashBase": _rnd(b["cashBase"], 2),
            "equityBase": _rnd(b["equityBase"], 2),
            "valueBase": _rnd(b["valueBase"], 2),
            "weightPct": _rnd(w_pct, 2),
        }

    exp_market: dict[str, Any] = {}
    for mkt, b in sorted(by_market.items()):
        w_pct = (b["valueBase"] / total_mv_base * 100.0) if total_mv_base > 1e-12 else 0.0
        exp_market[mkt] = {
            "valueBase": _rnd(b["valueBase"], 2),
            "weightPct": _rnd(w_pct, 2),
            "count": b["count"],
        }

    exp_asset: dict[str, Any] = {}
    for at, b in sorted(by_asset.items()):
        w_pct = (b["valueBase"] / total_mv_base * 100.0) if total_mv_base > 1e-12 else 0.0
        exp_asset[at] = {
            "valueBase": _rnd(b["valueBase"], 2),
            "weightPct": _rnd(w_pct, 2),
            "count": b["count"],
        }

    exp_industry: dict[str, Any] = {}
    for ind_name, b in sorted(by_industry.items(), key=lambda kv: -kv[1]["valueBase"]):
        w_pct = (b["valueBase"] / total_mv_base * 100.0) if total_mv_base > 1e-12 else 0.0
        exp_industry[ind_name] = {
            "valueBase": _rnd(b["valueBase"], 2),
            "weightPct": _rnd(w_pct, 2),
            "count": b["count"],
        }

    # Risk Warnings
    risk_warnings: list[dict[str, Any]] = []
    if top1_sym and top1_w > risk_cfg["singlePositionMaxPct"]:
        risk_warnings.append({
            "code": "SINGLE_POSITION_CONCENTRATION",
            "severity": "WARN",
            "symbol": top1_sym,
            "value": _rnd(top1_w, 2),
            "threshold": risk_cfg["singlePositionMaxPct"],
            "message": f"单一标的 {top1_sym} 占股票仓位 {top1_w:.1f}% > {risk_cfg['singlePositionMaxPct']:.1f}%",
            "detail": f"单一标的 {top1_sym} 占股票仓位 {top1_w:.1f}% > {risk_cfg['singlePositionMaxPct']:.1f}%",
        })
    if top3_w > risk_cfg["top3MaxPct"] and len(pos_items) >= 3:
        risk_warnings.append({
            "code": "TOP3_CONCENTRATION",
            "severity": "WARN",
            "value": _rnd(top3_w, 2),
            "threshold": risk_cfg["top3MaxPct"],
            "message": f"前三大持仓占比 {top3_w:.1f}% > {risk_cfg['top3MaxPct']:.1f}%",
            "detail": f"前三大持仓占比 {top3_w:.1f}% > {risk_cfg['top3MaxPct']:.1f}%",
        })
    if hhi_eq > risk_cfg["hhiWarning"] and len(pos_items) >= 2:
        risk_warnings.append({
            "code": "HIGH_HHI",
            "severity": "WARN",
            "value": _rnd(hhi_eq, 1),
            "threshold": risk_cfg["hhiWarning"],
            "message": f"持仓 HHI={hhi_eq:.0f} > {risk_cfg['hhiWarning']:.0f}（等效持股数 {eff_n:.1f}）",
            "detail": f"持仓 HHI={hhi_eq:.0f} > {risk_cfg['hhiWarning']:.0f}（等效持股数 {eff_n:.1f}）",
        })
    for mkt, mb in exp_market.items():
        if mb["weightPct"] > risk_cfg["marketMaxPct"] and len(exp_market) >= 1:
            risk_warnings.append({
                "code": "MARKET_CONCENTRATION",
                "severity": "INFO",
                "market": mkt,
                "value": mb["weightPct"],
                "threshold": risk_cfg["marketMaxPct"],
                "message": f"{mkt} 市场占股票仓位 {mb['weightPct']:.1f}% > {risk_cfg['marketMaxPct']:.1f}%",
                "detail": f"{mkt} 市场占股票仓位 {mb['weightPct']:.1f}% > {risk_cfg['marketMaxPct']:.1f}%",
            })

    ext_total_mv = total_mv_base + total_ext_delta_base
    ext_delta_pct = (total_ext_delta_base / total_mv_base * 100.0) if (ext_positions and total_mv_base > 1e-12) else None
    day_fx_all = total_day_fx_pnl_base + total_cash_fx_pnl_base

    return {
        "baseCurrency": base_ccy,
        "valuationBasis": "REGULAR_SESSION",
        "dayFxAttributionAvailable": has_prev_matrix,
        "summary": {
            "totalAssetsBase": _rnd(total_assets_base, 2),
            "totalNavBase": _rnd(total_assets_base, 2),
            "totalMarketValueBase": _rnd(total_mv_base, 2),
            "equityValueBase": _rnd(total_mv_base, 2),
            "marketValueBase": _rnd(total_mv_base, 2),
            "totalCashBase": _rnd(total_cash_base, 2),
            "cashValueBase": _rnd(total_cash_base, 2),
            "totalCostBase": _rnd(total_cost_base, 2),
            "investedRatioPct": _rnd(invested_ratio, 2),
            "unrealizedPnlBase": _rnd(total_unrealized_base, 2),
            "unrealizedPnlPct": _rnd(total_unreal_pct, 2),
            "totalPnlBase": _rnd(total_unrealized_base, 2),
            "totalPnlPct": _rnd(total_unreal_pct, 2),
            "realizedPnlBase": _rnd(total_realized_base, 2),
            "dayPnlBase": _rnd(total_day_with_cash, 2),
            "dayPnlTotalBase": _rnd(total_day_with_cash, 2),
            "dayPnlEquityTotalBase": _rnd(total_day_pnl_base, 2),
            "dayPricePnlBase": _rnd(total_day_asset_pnl_base, 2),
            "dayPnlAssetBase": _rnd(total_day_asset_pnl_base, 2),
            "dayFxPnlBase": _rnd(day_fx_all, 2),
            "dayPnlFxBase": _rnd(day_fx_all, 2),
            "dayPnlEquityFxBase": _rnd(total_day_fx_pnl_base, 2),
            "dayPnlCashFxBase": _rnd(total_cash_fx_pnl_base, 2),
            "dayCrossPnlBase": _rnd(total_day_cross_pnl_base, 2),
            "dayPnlCrossBase": _rnd(total_day_cross_pnl_base, 2),
            "dayPnlPct": _rnd(day_ret_pct, 2),
            "dayReturnPct": _rnd(day_ret_pct, 2),
            "positionCount": len(pos_items),
        },
        "dailyAttribution": {
            "assetPnlBase": _rnd(total_day_asset_pnl_base, 2),
            "fxPnlBase": _rnd(day_fx_all, 2),
            "crossPnlBase": _rnd(total_day_cross_pnl_base, 2),
            "totalPnlBase": _rnd(total_day_with_cash, 2),
        },
        "cash": cash_items,
        "positions": pos_items,
        "exposure": {
            "byCurrency": exp_currency,
            "byMarket": exp_market,
            "byAssetType": exp_asset,
            "byIndustry": exp_industry,
            "bySector": exp_industry,
        },
        "concentration": {
            "top1Symbol": top1_sym,
            "top1WeightPct": _rnd(top1_w, 2),
            "top3WeightPct": _rnd(top3_w, 2),
            "top5WeightPct": _rnd(top5_w, 2),
            "hhi": _rnd(hhi_eq, 1),
            "hhiTotalAssets": _rnd(hhi_tot, 1),
            "effectiveN": _rnd(eff_n, 2),
        },
        "riskWarnings": risk_warnings,
        "rebalanceSuggestions": rebalance,
        "extendedHoursOverlay": {
            "hasExtendedData": len(ext_positions) > 0,
            "activeCount": len(ext_positions),
            "totalMarketValueBase": _rnd(ext_total_mv, 2) if ext_positions else None,
            "indicativeNavBase": _rnd(total_assets_base + total_ext_delta_base, 2) if ext_positions else None,
            "totalDeltaBase": _rnd(total_ext_delta_base, 2) if ext_positions else None,
            "deltaPnlBase": _rnd(total_ext_delta_base, 2) if ext_positions else None,
            "totalDeltaPct": _rnd(ext_delta_pct, 2),
            "positions": ext_positions,
            "items": ext_positions,
        },
    }


# =============================================================================
# 8. Five-Category Debounced AlertEvaluator & 4 Idempotent needsFullRefresh Rules
# =============================================================================

def _extract_prev_rule_states(alert_state: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(alert_state, dict):
        return {}
    if isinstance(alert_state.get("rules"), dict):
        return alert_state["rules"]
    if isinstance(alert_state.get("states"), dict):
        return alert_state["states"]
    # Support flat dict keyed directly by "ruleId::symbol"
    return {k: v for k, v in alert_state.items() if "::" in str(k) and isinstance(v, dict)}


def _eval_single_rule_on_row(
    rule: dict[str, Any],
    row: dict[str, Any],
    prev_st: dict[str, Any],
    board: dict[str, Any],
    now_dt: datetime,
) -> tuple[bool, bool, Any, str, str | None, list[str] | None]:
    """
    Evaluate one rule against one row.
    Returns:
      (condition_met, rearm_met, observed_value, message, new_marker, new_seen_ann_ids)
    """
    rtype = str(rule.get("ruleType") or "").strip()
    params = rule.get("params") if isinstance(rule.get("params"), dict) else {}
    hyst = max(0.0, _clean_float(rule.get("hysteresisPct")) or 0.0)
    sym = str(row.get("symbol") or "")
    name = str(row.get("name") or sym)
    quote = row.get("quote") if isinstance(row.get("quote"), dict) else {}
    ind = row.get("indicators") if isinstance(row.get("indicators"), dict) else {}
    live = ind.get("live") if isinstance(ind.get("live"), dict) else {}

    price = _clean_float(quote.get("price"))
    prev_price_q = _clean_float(quote.get("prevClose"))
    prev_val_st = _clean_float(prev_st.get("lastValue"))
    pct = _clean_float(quote.get("pct"))
    if pct is None and price is not None and prev_price_q is not None and prev_price_q > 1e-12:
        pct = (price / prev_price_q - 1.0) * 100.0
    turnover = _clean_float(quote.get("turnover"))
    amp = _clean_float(live.get("amplitudePct"))
    if amp is None:
        amp = _clean_float(ind.get("amplitudePct"))
    ivr = _clean_float(live.get("intradayVolRatio"))
    if ivr is None:
        ivr = _clean_float(ind.get("intradayVolRatio"))
    high52 = _clean_float(ind.get("high52w"))
    low52 = _clean_float(ind.get("low52w"))
    dd52 = _clean_float(live.get("ddFrom52wHighPct"))
    if dd52 is None:
        dd52 = _clean_float(ind.get("ddFrom52wHighPct"))
    bias250 = _clean_float(live.get("bias250"))
    if bias250 is None:
        bias250 = _clean_float(ind.get("bias250"))

    thr = _clean_float(params.get("threshold"))
    h_frac = hyst / 100.0

    # --- 1. PRICE ---
    if rtype == "price_gte":
        if price is None or thr is None:
            return False, False, price, "", None, None
        met = price >= thr
        rearm = price < thr * (1.0 - h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 现价 {price:.4g} >= {thr:.4g}", None, None

    if rtype == "price_lte":
        if price is None or thr is None:
            return False, False, price, "", None, None
        met = price <= thr
        rearm = price > thr * (1.0 + h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 现价 {price:.4g} <= {thr:.4g}", None, None

    if rtype == "cross_above":
        ref = prev_val_st if prev_val_st is not None else prev_price_q
        if price is None or thr is None or ref is None:
            return False, False, price, "", None, None
        met = (ref <= thr) and (price > thr)
        rearm = price < thr * (1.0 - h_frac) if hyst > 0.0 else (price <= thr)
        return met, rearm, price, f"{name} 向上突破 {thr:.4g}（现价 {price:.4g}）", None, None

    if rtype == "cross_below":
        ref = prev_val_st if prev_val_st is not None else prev_price_q
        if price is None or thr is None or ref is None:
            return False, False, price, "", None, None
        met = (ref >= thr) and (price < thr)
        rearm = price > thr * (1.0 + h_frac) if hyst > 0.0 else (price >= thr)
        return met, rearm, price, f"{name} 向下跌破 {thr:.4g}（现价 {price:.4g}）", None, None

    if rtype == "break_52w_high":
        if price is None or high52 is None:
            return False, False, price, "", None, None
        met = price >= high52
        rearm = price < high52 * (1.0 - h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 突破52周高点 {high52:.4g}（现价 {price:.4g}）", None, None

    if rtype == "break_52w_low":
        if price is None or low52 is None:
            return False, False, price, "", None, None
        met = price <= low52
        rearm = price > low52 * (1.0 + h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 跌破52周低点 {low52:.4g}（现价 {price:.4g}）", None, None

    # --- 2. INTRADAY ---
    if rtype == "pct_gte":
        if pct is None or thr is None:
            return False, False, pct, "", None, None
        met = pct >= thr
        rearm = pct < (thr - hyst) if hyst > 0.0 else (not met)
        return met, rearm, _rnd(pct, 2), f"{name} 涨幅 {pct:.2f}% >= {thr:.2f}%", None, None

    if rtype == "pct_lte":
        if pct is None or thr is None:
            return False, False, pct, "", None, None
        met = pct <= thr
        rearm = pct > (thr + hyst) if hyst > 0.0 else (not met)
        return met, rearm, _rnd(pct, 2), f"{name} 跌幅 {pct:.2f}% <= {thr:.2f}%", None, None

    if rtype == "amplitude_gte":
        if amp is None or thr is None:
            return False, False, amp, "", None, None
        met = amp >= thr
        rearm = amp < (thr - hyst) if hyst > 0.0 else (not met)
        return met, rearm, amp, f"{name} 振幅 {amp:.2f}% >= {thr:.2f}%", None, None

    if rtype == "intraday_vol_ratio_gte":
        if ivr is None or thr is None:
            return False, False, ivr, "", None, None
        met = ivr >= thr
        rearm = ivr < thr * (1.0 - h_frac) if hyst > 0.0 else (not met)
        return met, rearm, ivr, f"{name} 盘中量比 {ivr:.2f} >= {thr:.2f}", None, None

    if rtype == "turnover_gte":
        if turnover is None or thr is None:
            return False, False, turnover, "", None, None
        met = turnover >= thr
        rearm = turnover < thr * (1.0 - h_frac) if hyst > 0.0 else (not met)
        return met, rearm, turnover, f"{name} 换手率 {turnover:.2f}% >= {thr:.2f}%", None, None

    # --- 3. TECHNICAL ---
    if rtype == "macd_golden_cross":
        sig = (ind.get("macd") or {}).get("signal")
        met = sig == "GOLDEN_CROSS"
        return met, (not met), sig, f"{name} MACD 金叉", None, None

    if rtype == "macd_dead_cross":
        sig = (ind.get("macd") or {}).get("signal")
        met = sig == "DEAD_CROSS"
        return met, (not met), sig, f"{name} MACD 死叉", None, None

    if rtype == "kdj_golden_cross":
        sig = (ind.get("kdj") or {}).get("signal")
        met = sig == "GOLDEN_CROSS"
        return met, (not met), sig, f"{name} KDJ 金叉", None, None

    if rtype == "kdj_dead_cross":
        sig = (ind.get("kdj") or {}).get("signal")
        met = sig == "DEAD_CROSS"
        return met, (not met), sig, f"{name} KDJ 死叉", None, None

    if rtype in ("price_cross_ma_up", "price_cross_ma_down"):
        period = int(_clean_float(params.get("period")) or 20)
        ma_val = _clean_float(ind.get(f"sma{period}"))
        cross_map = ind.get("maCrosses") if isinstance(ind.get("maCrosses"), dict) else {}
        cross_sig = cross_map.get(str(period))
        ref = prev_val_st if prev_val_st is not None else prev_price_q
        if rtype == "price_cross_ma_up":
            met = (cross_sig == "UP") or (
                price is not None and ref is not None and ma_val is not None and ref <= ma_val and price > ma_val
            )
            rearm = (price < ma_val * (1.0 - h_frac)) if (price is not None and ma_val is not None and hyst > 0.0) else (not met)
            return met, rearm, price, f"{name} 上穿 MA{period} ({ma_val})", None, None
        else:
            met = (cross_sig == "DOWN") or (
                price is not None and ref is not None and ma_val is not None and ref >= ma_val and price < ma_val
            )
            rearm = (price > ma_val * (1.0 + h_frac)) if (price is not None and ma_val is not None and hyst > 0.0) else (not met)
            return met, rearm, price, f"{name} 下穿 MA{period} ({ma_val})", None, None

    if rtype == "boll_break_up":
        b_up = _clean_float((ind.get("boll") or {}).get("up"))
        if price is None or b_up is None:
            return False, False, price, "", None, None
        met = price > b_up
        rearm = price < b_up * (1.0 - h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 突破布林上轨 {b_up:.4g}（现价 {price:.4g}）", None, None

    if rtype == "boll_break_low":
        b_low = _clean_float((ind.get("boll") or {}).get("low"))
        if price is None or b_low is None:
            return False, False, price, "", None, None
        met = price < b_low
        rearm = price > b_low * (1.0 + h_frac) if hyst > 0.0 else (not met)
        return met, rearm, price, f"{name} 跌破布林下轨 {b_low:.4g}（现价 {price:.4g}）", None, None

    if rtype == "divergence_bull":
        div = ind.get("divergence") or {}
        met = bool(div.get("bullish"))
        return met, (not met), div.get("basis"), f"{name} 出现底背离({div.get('basis')})", None, None

    if rtype == "divergence_bear":
        div = ind.get("divergence") or {}
        met = bool(div.get("bearish"))
        return met, (not met), div.get("basis"), f"{name} 出现顶背离({div.get('basis')})", None, None

    if rtype == "mtf_resonance_change":
        cur_res = ind.get("mtfResonance")
        prev_res = prev_st.get("lastSeenMarker") or ind.get("prevMtfResonance")
        target = params.get("target")
        if cur_res is None:
            return False, False, None, "", None, None
        changed = (prev_res is not None) and (cur_res != prev_res)
        met = changed and (target is None or cur_res == target)
        return met, (not met), cur_res, f"{name} 多周期共振切换: {prev_res} -> {cur_res}", str(cur_res), None

    # --- 4. EXTREME ---
    if rtype in ("rsi_gte", "rsi_lte"):
        period = int(_clean_float(params.get("period")) or 14)
        if period not in (6, 12, 14, 24):
            period = 14
        rsi_val = _clean_float(ind.get(f"rsi{period}"))
        if rsi_val is None or thr is None:
            return False, False, rsi_val, "", None, None
        if rtype == "rsi_gte":
            met = rsi_val >= thr
            rearm = rsi_val < (thr - hyst) if hyst > 0.0 else (not met)
            return met, rearm, rsi_val, f"{name} RSI({period})={rsi_val:.2f} >= {thr:.2f}", None, None
        else:
            met = rsi_val <= thr
            rearm = rsi_val > (thr + hyst) if hyst > 0.0 else (not met)
            return met, rearm, rsi_val, f"{name} RSI({period})={rsi_val:.2f} <= {thr:.2f}", None, None

    if rtype in ("kdj_j_gte", "kdj_j_lte"):
        jv = _clean_float((ind.get("kdj") or {}).get("j"))
        if jv is None or thr is None:
            return False, False, jv, "", None, None
        if rtype == "kdj_j_gte":
            met = jv >= thr
            rearm = jv < (thr - hyst) if hyst > 0.0 else (not met)
            return met, rearm, jv, f"{name} KDJ J={jv:.2f} >= {thr:.2f}", None, None
        else:
            met = jv <= thr
            rearm = jv > (thr + hyst) if hyst > 0.0 else (not met)
            return met, rearm, jv, f"{name} KDJ J={jv:.2f} <= {thr:.2f}", None, None

    if rtype in ("boll_pctb_gte", "boll_pctb_lte"):
        pctb = _clean_float(live.get("bollPctB"))
        if pctb is None:
            pctb = _clean_float((ind.get("boll") or {}).get("pctB"))
        if pctb is None or thr is None:
            return False, False, pctb, "", None, None
        if rtype == "boll_pctb_gte":
            met = pctb >= thr
            rearm = pctb < (thr - h_frac) if hyst > 0.0 else (not met)
            return met, rearm, pctb, f"{name} BOLL %B={pctb:.3f} >= {thr:.3f}", None, None
        else:
            met = pctb <= thr
            rearm = pctb > (thr + h_frac) if hyst > 0.0 else (not met)
            return met, rearm, pctb, f"{name} BOLL %B={pctb:.3f} <= {thr:.3f}", None, None

    if rtype == "dd_from_52w_lte":
        if dd52 is None or thr is None:
            return False, False, dd52, "", None, None
        met = dd52 <= thr
        rearm = dd52 > (thr + hyst) if hyst > 0.0 else (not met)
        return met, rearm, dd52, f"{name} 距52周高点回撤 {dd52:.2f}% <= {thr:.2f}%", None, None

    if rtype == "dca_ma250_bias_lte":
        if bias250 is None or thr is None:
            return False, False, bias250, "", None, None
        met = bias250 <= thr
        rearm = bias250 > (thr + hyst) if hyst > 0.0 else (not met)
        return met, rearm, bias250, f"{name} MA250偏离 {bias250:.2f}% <= {thr:.2f}%", None, None

    # --- 5. EVENT ---
    now_day = now_dt.date().toordinal() - _EPOCH_ORDINAL

    if rtype == "earnings_within_days":
        days = int(_clean_float(params.get("days")) or 7)
        cal = board.get("calendarEvents") if isinstance(board.get("calendarEvents"), list) else []
        for ev in cal:
            if not isinstance(ev, dict):
                continue
            if ev.get("symbol") == sym and str(ev.get("category") or ev.get("type") or "").upper() == "EARNINGS":
                ed_str = str(ev.get("date") or "")[:10]
                if len(ed_str) == 10:
                    diff = epoch_day(ed_str) - now_day
                    if 0 <= diff <= days:
                        return True, False, diff, f"{name} 距财报日({ed_str})仅 {diff} 天", ed_str, None
        return False, True, None, "", None, None

    if rtype == "ex_dividend_soon":
        days = int(_clean_float(params.get("days")) or 7)
        cal = board.get("calendarEvents") if isinstance(board.get("calendarEvents"), list) else []
        for ev in cal:
            if not isinstance(ev, dict):
                continue
            if ev.get("symbol") == sym and str(ev.get("category") or ev.get("type") or "").upper() in ("EX_DIVIDEND", "DIVIDEND"):
                ed_str = str(ev.get("date") or "")[:10]
                if len(ed_str) == 10:
                    diff = epoch_day(ed_str) - now_day
                    if 0 <= diff <= days:
                        return True, False, diff, f"{name} 距除息日({ed_str})仅 {diff} 天", ed_str, None
        # Fallback to recent DIVIDEND_BUYBACK announcement within `days`
        anns = (row.get("announcements") or {}).get("items") or []
        for ann in anns:
            if not isinstance(ann, dict):
                continue
            if str(ann.get("category") or "").upper() == "DIVIDEND_BUYBACK":
                ad_str = str(ann.get("date") or "")[:10]
                if len(ad_str) == 10:
                    diff = now_day - epoch_day(ad_str)
                    if 0 <= diff <= days:
                        aid = str(ann.get("id") or ad_str)
                        seen = set(prev_st.get("seenAnnouncementIds") or [])
                        if aid not in seen:
                            return True, True, ad_str, f"{name} 近期分红/回购公告: {ann.get('titleZh') or ann.get('title')}", aid, sorted(seen | {aid})
        return False, True, None, "", None, None

    if rtype == "new_financial_report":
        fm = row.get("fundamentalMetrics") if isinstance(row.get("fundamentalMetrics"), dict) else {}
        fund_lat = (row.get("fundamentals") or {}).get("latest") if isinstance(row.get("fundamentals"), dict) else {}
        rdate = fm.get("reportDate") or (fund_lat.get("reportDate") if isinstance(fund_lat, dict) else None)
        ndate = fm.get("noticeDate") or (fund_lat.get("noticeDate") if isinstance(fund_lat, dict) else None)
        if not rdate:
            return False, True, None, "", None, None
        marker = f"{rdate}|{ndate or ''}"
        prev_marker = prev_st.get("lastSeenMarker")
        within_days = int(_clean_float(params.get("withinDays")) or 3)
        if prev_marker is not None:
            if marker != prev_marker and str(rdate) >= str(prev_marker).split("|")[0]:
                return True, True, rdate, f"{name} 发布新财报 {rdate}（公告日 {ndate or '—'}）", marker, None
            return False, True, rdate, "", marker, None
        # First sight: only trigger if noticeDate is fresh within withinDays (or explicit triggerOnFirstSeen)
        if params.get("triggerOnFirstSeen"):
            return True, True, rdate, f"{name} 财报 {rdate}", marker, None
        if ndate and len(str(ndate)) >= 10:
            age = now_day - epoch_day(str(ndate)[:10])
            if 0 <= age <= within_days:
                return True, True, rdate, f"{name} 最新财报 {rdate}（公告日 {ndate}）", marker, None
        return False, True, rdate, "", marker, None

    if rtype == "announcement_keyword":
        kws = [str(k).strip().lower() for k in (params.get("keywords") or []) if str(k).strip()]
        cat_filter = {str(c).upper() for c in (params.get("categories") or []) if str(c).strip()}
        if not kws:
            return False, True, None, "", None, None
        anns = (row.get("announcements") or {}).get("items") or []
        seen = set(str(x) for x in (prev_st.get("seenAnnouncementIds") or []))
        matched: list[dict[str, Any]] = []
        for ann in anns:
            if not isinstance(ann, dict):
                continue
            aid = str(ann.get("id") or f"{ann.get('date')}:{ann.get('title')}")
            if aid in seen:
                continue
            if cat_filter and str(ann.get("category") or "").upper() not in cat_filter:
                continue
            text = f"{ann.get('title') or ''} {ann.get('titleZh') or ''}".lower()
            hit_kw = next((kw for kw in kws if kw in text), None)
            if hit_kw is not None:
                matched.append({"id": aid, "kw": hit_kw, "title": ann.get("titleZh") or ann.get("title") or "", "date": ann.get("date")})
        if matched:
            new_seen = sorted(seen | {m["id"] for m in matched})[-200:]
            first = matched[0]
            return True, True, first["kw"], f"{name} 公告命中关键词「{first['kw']}」: {first['title']}", first["id"], new_seen
        return False, True, None, "", None, list(seen)[-200:]

    return False, False, None, "", None, None


def _check_needs_full_refresh(
    quotes_bundle: dict[str, Any] | None,
    prev_board: dict[str, Any] | None,
    board_out: dict[str, Any],
    alerts: dict[str, Any] | None,
    alert_state: dict[str, Any] | None,
    settings: dict[str, Any] | None,
    now_dt: datetime,
) -> tuple[bool, str | None]:
    """
    Evaluate 4 strictly idempotent needsFullRefresh conditions for fast-polling mode:
      1. MISSING_PREV_BOARD
      2. UNIVERSE_SYMBOL_ADDED
      3. MARKET_SESSION_ROLLOVER
      4. TECH_OR_EVENT_STALE
    """
    # Condition 1: MISSING_PREV_BOARD
    if not isinstance(prev_board, dict) or not prev_board.get("rows"):
        return True, "MISSING_PREV_BOARD"

    prev_syms = {str(r.get("symbol")) for r in prev_board.get("rows", []) if isinstance(r, dict) and r.get("symbol")}
    prev_bench = set((prev_board.get("benchmarks") or {}).keys()) if isinstance(prev_board.get("benchmarks"), dict) else set()
    known_syms = prev_syms | prev_bench

    # Condition 2: UNIVERSE_SYMBOL_ADDED
    if isinstance(quotes_bundle, dict):
        q_map = _extract_quotes_map(quotes_bundle)
        added = [s for s in q_map.keys() if s not in known_syms and not s.startswith("IDX:")]
        if added:
            return True, "UNIVERSE_SYMBOL_ADDED"

    # Condition 3: MARKET_SESSION_ROLLOVER
    prev_sessions = (prev_board.get("meta") or {}).get("sessions") if isinstance(prev_board.get("meta"), dict) else {}
    cur_sessions = (board_out.get("meta") or {}).get("sessions") if isinstance(board_out.get("meta"), dict) else {}
    if isinstance(prev_sessions, dict) and isinstance(cur_sessions, dict):
        for mkt, cur_s in cur_sessions.items():
            if not isinstance(cur_s, dict):
                continue
            prv_s = prev_sessions.get(mkt) if isinstance(prev_sessions.get(mkt), dict) else {}
            cur_d = str(cur_s.get("localDate") or "")
            prv_d = str(prv_s.get("localDate") or "")
            if cur_d and prv_d and cur_d > prv_d:
                return True, "MARKET_SESSION_ROLLOVER"
            cur_st = str(cur_s.get("state") or "").upper()
            prv_st = str(prv_s.get("state") or "").upper()
            if cur_st == "CLOSED" and prv_st and prv_st != "CLOSED":
                # Trigger full refresh only if this market still has incomplete lastBar
                has_incomplete = any(
                    str(r.get("market") or "").upper() == str(mkt).upper()
                    and isinstance(r.get("klineMeta"), dict)
                    and r["klineMeta"].get("lastBarComplete") is False
                    for r in prev_board.get("rows", [])
                    if isinstance(r, dict)
                )
                if has_incomplete:
                    return True, "MARKET_SESSION_ROLLOVER"

    # Condition 4: TECH_OR_EVENT_STALE (idempotent via generatedAtUtc / lastFullRefreshDates)
    max_age_h = _clean_float((settings or {}).get("fullRefreshMaxAgeHours")) if isinstance(settings, dict) else None
    if max_age_h is None or max_age_h <= 0.0:
        max_age_h = 12.0

    prev_gen = _parse_utc_dt((prev_board.get("meta") or {}).get("generatedAtUtc")) if isinstance(prev_board.get("meta"), dict) else None
    if prev_gen is not None:
        age_hours = (now_dt - prev_gen).total_seconds() / 3600.0
        if age_hours > max_age_h:
            return True, "TECH_OR_EVENT_STALE"

    # Also check if enabled technical/event alerts exist while a closed market's kline endDate lags its localDate
    rules = (alerts or {}).get("rules") if isinstance(alerts, dict) else []
    has_tech_or_event = any(
        isinstance(r, dict)
        and r.get("enabled", True)
        and (r.get("ruleType") in _TECHNICAL_ALERT_TYPES or r.get("ruleType") in _EVENT_ALERT_TYPES)
        for r in (rules or [])
    )
    if has_tech_or_event and isinstance(cur_sessions, dict):
        last_ref_dates = (alert_state or {}).get("lastFullRefreshDates") if isinstance(alert_state, dict) else {}
        if not isinstance(last_ref_dates, dict):
            last_ref_dates = {}
        for mkt, cur_s in cur_sessions.items():
            if not isinstance(cur_s, dict):
                continue
            if str(cur_s.get("state") or "").upper() != "CLOSED":
                continue
            loc_d = str(cur_s.get("localDate") or "")
            if not loc_d:
                continue
            if str(last_ref_dates.get(mkt) or "") >= loc_d:
                # Already refreshed for this market's localDate -> strictly idempotent!
                continue
            # Check if any symbol in this market has klineMeta.endDate < loc_d and klineMeta.lastBarComplete is False
            lagging = any(
                str(r.get("market") or "").upper() == str(mkt).upper()
                and isinstance(r.get("klineMeta"), dict)
                and str(r["klineMeta"].get("endDate") or "") < loc_d
                and r["klineMeta"].get("lastBarComplete") is False
                for r in prev_board.get("rows", [])
                if isinstance(r, dict)
            )
            if lagging:
                return True, "TECH_OR_EVENT_STALE"

    return False, None


def evaluate_alerts(
    board: dict[str, Any],
    alerts: dict[str, Any] | None,
    alert_state: dict[str, Any] | None,
    mode: str = "full",
    now_utc: str | None = None,
) -> dict[str, Any]:
    """
    Evaluate all 5 categories of AlertRules with compound key f'{ruleId}::{symbol}',
    wildcard '*' expansion, hysteresis re-arming, cooldown, and edge/level/once modes.
    """
    meta = board.get("meta") if isinstance(board.get("meta"), dict) else {}
    now_dt = _parse_utc_dt(now_utc) or _parse_utc_dt(meta.get("generatedAtUtc")) or datetime.now(timezone.utc)
    now_iso = _iso_utc(now_dt)

    rows = [r for r in (board.get("rows") or []) if isinstance(r, dict) and r.get("symbol")]
    rows_by_sym = {str(r["symbol"]): r for r in rows}
    non_index_rows = [r for r in rows if str(r.get("assetType") or "").upper() != "INDEX"]

    prev_rules_map = _extract_prev_rule_states(alert_state)
    next_rules_map: dict[str, dict[str, Any]] = {k: dict(v) for k, v in prev_rules_map.items()}
    prev_history = list((alert_state or {}).get("history") or []) if isinstance(alert_state, dict) else []

    alerts_cfg = alerts if isinstance(alerts, dict) else {}
    global_cooldown = _clean_float(alerts_cfg.get("globalCooldownMinutes"))
    if global_cooldown is None:
        global_cooldown = 60.0
    rules_list = alerts_cfg.get("rules") if isinstance(alerts_cfg.get("rules"), list) else []

    newly_triggered: list[dict[str, Any]] = []
    active_alerts: list[dict[str, Any]] = []

    for rule in rules_list:
        if not isinstance(rule, dict):
            continue
        if not rule.get("enabled", True):
            continue

        rule_id = str(rule.get("id") or "").strip()
        if not rule_id:
            continue

        raw_sym = str(rule.get("symbol") or "").strip()
        params = rule.get("params") if isinstance(rule.get("params"), dict) else {}
        if raw_sym in ("*", "ALL"):
            mkt_filter = str(params.get("market") or "").upper()
            targets = [
                r for r in non_index_rows
                if not mkt_filter or str(r.get("market") or "").upper() == mkt_filter
            ]
        else:
            r_obj = rows_by_sym.get(raw_sym)
            targets = [r_obj] if r_obj is not None else []

        trigger_mode = str(rule.get("triggerMode") or "edge").lower()
        cd_min = _clean_float(rule.get("cooldownMinutes"))
        if cd_min is None:
            cd_min = global_cooldown
        cd_min = max(0.0, cd_min)

        for row in targets:
            sym = str(row["symbol"])
            state_key = f"{rule_id}::{sym}"
            prev_st = prev_rules_map.get(state_key) if isinstance(prev_rules_map.get(state_key), dict) else {}

            cond_met, rearm_met, obs_val, msg, new_marker, new_seen_ids = _eval_single_rule_on_row(
                rule, row, prev_st, board, now_dt
            )

            was_armed = prev_st.get("armed", True)
            last_trig_iso = prev_st.get("lastTriggeredUtc")
            last_trig_dt = _parse_utc_dt(last_trig_iso)
            trig_count = int(prev_st.get("triggerCount") or 0)

            cooldown_ok = True
            if last_trig_dt is not None and cd_min > 0.0:
                elapsed_min = (now_dt - last_trig_dt).total_seconds() / 60.0
                cooldown_ok = elapsed_min >= cd_min

            fired = False
            next_armed = bool(was_armed)

            is_discrete_event = rule.get("ruleType") in ("announcement_keyword", "new_financial_report")
            if cond_met:
                if trigger_mode == "once":
                    if trig_count == 0:
                        fired = True
                        next_armed = False
                elif trigger_mode in ("level", "repeat"):
                    if cooldown_ok:
                        fired = True
                else:  # "edge"
                    if was_armed and cooldown_ok:
                        fired = True
                        next_armed = True if is_discrete_event else False
            else:
                if trigger_mode == "edge" and (not was_armed) and rearm_met:
                    next_armed = True

            if fired:
                trig_count += 1
                last_trig_iso = now_iso

            next_st: dict[str, Any] = {
                "ruleId": rule_id,
                "symbol": sym,
                "active": bool(cond_met),
                "armed": next_armed,
                "lastConditionMet": bool(cond_met),
                "lastTriggeredUtc": last_trig_iso,
                "lastValue": obs_val,
                "triggerCount": trig_count,
                "lastSeenMarker": new_marker if new_marker is not None else prev_st.get("lastSeenMarker"),
            }
            if new_seen_ids is not None:
                next_st["seenAnnouncementIds"] = new_seen_ids
            elif "seenAnnouncementIds" in prev_st:
                next_st["seenAnnouncementIds"] = list(prev_st["seenAnnouncementIds"])

            next_rules_map[state_key] = next_st

            event_obj = {
                "stateKey": state_key,
                "ruleId": rule_id,
                "symbol": sym,
                "name": row.get("name") or sym,
                "market": row.get("market"),
                "category": rule.get("category"),
                "ruleType": rule.get("ruleType"),
                "triggerMode": trigger_mode,
                "observedValue": obs_val,
                "value": obs_val,
                "params": params,
                "message": msg,
                "note": rule.get("note") or "",
                "triggeredAtUtc": now_iso if fired else last_trig_iso,
                "triggeredAt": now_iso if fired else last_trig_iso,
                "isNew": fired,
            }

            if cond_met:
                active_alerts.append(event_obj)
            if fired:
                newly_triggered.append(event_obj)

    next_history = (newly_triggered + prev_history)[:200]

    # Record market session dates & full refresh markers for idempotency
    prev_full_dates = dict((alert_state or {}).get("lastFullRefreshDates") or {}) if isinstance(alert_state, dict) else {}
    sessions = meta.get("sessions") if isinstance(meta.get("sessions"), dict) else {}
    cur_session_dates = {
        m: str(s.get("localDate"))
        for m, s in sessions.items()
        if isinstance(s, dict) and s.get("localDate")
    }
    if mode == "full":
        for m, d_str in cur_session_dates.items():
            prev_full_dates[m] = d_str

    next_alert_state: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "updatedAtUtc": now_iso,
        "lastFullRefreshUtc": now_iso if mode == "full" else (
            (alert_state or {}).get("lastFullRefreshUtc") if isinstance(alert_state, dict) else None
        ),
        "lastFullRefreshDates": prev_full_dates,
        "lastSessionDates": cur_session_dates,
        "lastKnownSymbols": sorted(rows_by_sym.keys()),
        "rules": next_rules_map,
        "history": next_history,
    }

    needs_refresh = False
    refresh_reason: str | None = None
    if mode == "fast" and not rows:
        needs_refresh = True
        refresh_reason = "MISSING_PREV_BOARD"

    return {
        "newlyTriggered": newly_triggered,
        "activeAlerts": active_alerts,
        "nextAlertState": next_alert_state,
        "needsFullRefresh": needs_refresh,
        "fullRefreshReason": refresh_reason,
    }


# =============================================================================
# 9. Dual Public Entry Points: enrich_full & enrich_quotes_fast
# =============================================================================

def _extract_quotes_map(quotes_bundle: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Defensively extract {symbol: quote_dict} from any quotes_bundle shape."""
    if not isinstance(quotes_bundle, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    if isinstance(quotes_bundle.get("quotes"), dict):
        for sym, q in quotes_bundle["quotes"].items():
            if isinstance(q, dict):
                out[str(sym)] = q
    if isinstance(quotes_bundle.get("rows"), list):
        for r in quotes_bundle["rows"]:
            if isinstance(r, dict) and r.get("symbol") and isinstance(r.get("quote"), dict):
                out[str(r["symbol"])] = r["quote"]
    if isinstance(quotes_bundle.get("benchmarks"), dict):
        for sym, b in quotes_bundle["benchmarks"].items():
            if isinstance(b, dict):
                q = b.get("quote") if isinstance(b.get("quote"), dict) else b
                if isinstance(q, dict) and ("price" in q or "pct" in q):
                    out[str(sym)] = q
    # Fallback: top-level {symbol: quote_dict}
    if not out:
        for k, v in quotes_bundle.items():
            if ":" in str(k) and isinstance(v, dict):
                out[str(k)] = v
    return out


def enrich_full(
    board: dict[str, Any],
    portfolio: dict[str, Any] | None,
    alerts: dict[str, Any] | None,
    alert_state: dict[str, Any] | None,
    settings: dict[str, Any] | None,
    compute_profile: str = "phase1_core",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Full analytics enrichment pipeline (pure function, zero I/O, zero mutation of inputs).
    Populates per-row indicators, chartSeedState, fundamentalMetrics, factorScore,
    plus board-level factors, dca snapshots, portfolio diagnostics, and alerts.
    Returns: (board_out, alert_result)
    """
    cfg = settings if isinstance(settings, dict) else {}
    boll_profile = "sample" if cfg.get("bollProfile") == "sample" else "population"
    chart_win = int(_clean_float(cfg.get("chartKlineWindow")) or 250)

    board_out = dict(board) if isinstance(board, dict) else {}
    board_out.setdefault("schemaVersion", SCHEMA_VERSION)
    meta = dict(board_out.get("meta") or {}) if isinstance(board_out.get("meta"), dict) else {}
    sessions = meta.get("sessions") if isinstance(meta.get("sessions"), dict) else {}
    fx_rates = board_out.get("fxRates") if isinstance(board_out.get("fxRates"), dict) else None
    klines = board_out.get("klines") if isinstance(board_out.get("klines"), dict) else {}
    benchmarks = board_out.get("benchmarks") if isinstance(board_out.get("benchmarks"), dict) else {}

    in_rows = board_out.get("rows") if isinstance(board_out.get("rows"), list) else []
    new_rows: list[dict[str, Any]] = []
    rows_by_sym: dict[str, dict[str, Any]] = {}

    for raw_row in in_rows:
        if not isinstance(raw_row, dict):
            continue
        row = dict(raw_row)
        sym = str(row.get("symbol") or "")
        mkt = str(row.get("market") or "").upper()
        bars = klines.get(sym) if isinstance(klines.get(sym), list) else []

        bench_sym = row.get("benchmarkSymbol")
        bench_bars = None
        if bench_sym:
            bench_bars = klines.get(bench_sym)
            if not isinstance(bench_bars, list) and isinstance(benchmarks.get(bench_sym), dict):
                bench_bars = benchmarks[bench_sym].get("klines")

        km = row.get("klineMeta") if isinstance(row.get("klineMeta"), dict) else {}
        adj_method = str(km.get("adjustMethod") or "qfq_geometric")
        last_bar_complete = bool(km.get("lastBarComplete", True))
        sess_meta = sessions.get(mkt) if isinstance(sessions.get(mkt), dict) else None

        # 1. Core 26 Technical Indicators + live sync
        ind = calc_indicators(
            bars,
            boll_profile=boll_profile,
            benchmark_bars=bench_bars if isinstance(bench_bars, list) else None,
            session_meta=sess_meta,
            adjust_method=adj_method,
            compute_profile=compute_profile,
        )
        ind = _update_live_indicators(ind, row.get("quote"), row, sess_meta, last_bar_complete)
        row["indicators"] = ind

        # 2. Markov chartSeedState (~160-300B per stock for zero-error 250-bar chart trim)
        row["chartSeedState"] = extract_chart_seed_state(bars, window_size=chart_win)

        # 3. Tier-A 28 Cross-Market Fundamental Metrics
        row["fundamentalMetrics"] = calc_fundamental_metrics(row, fx_rates, bars)

        new_rows.append(row)
        if sym:
            rows_by_sym[sym] = row

    # 3b. Heterogeneous financial report periodType market-level warning isolation
    annotate_period_comparison_warnings(new_rows)

    # 4. 6-Factor Within-Market Standardization, Sample Gate & Pure Price/Volume RankIC Validation
    factors_summary, row_factor_map = calc_factor_scores(new_rows, cfg)
    factors_summary["validation"] = calc_factor_validation(new_rows, klines)
    for row in new_rows:
        sym = str(row.get("symbol") or "")
        row["factorScore"] = row_factor_map.get(sym)

    board_out["rows"] = new_rows
    board_out["factors"] = factors_summary

    # 4b. Cross-Market Dual-Track Correlation Matrix (weekly26 + daily60)
    board_out["corrMatrix"] = calc_corr_matrix(new_rows, klines)

    # 5. DCA Snapshots
    board_out["dca"] = _enrich_dca_snapshots(board_out, cfg)

    # 6. Cross-Currency Portfolio Diagnostics
    board_out["portfolio"] = calc_portfolio_diagnostics(portfolio, rows_by_sym, fx_rates, cfg)

    # 7. 5-Category Debounced AlertEvaluator (full mode)
    alert_result = evaluate_alerts(
        board_out,
        alerts,
        alert_state,
        mode="full",
        now_utc=meta.get("generatedAtUtc"),
    )
    board_out["alerts"] = {
        "activeAlerts": alert_result["activeAlerts"],
        "newlyTriggered": alert_result["newlyTriggered"],
        "recentHistory": alert_result["nextAlertState"].get("history", [])[:50],
    }
    board_out["meta"] = meta
    return board_out, alert_result


def enrich_quotes_fast(
    quotes_bundle: dict[str, Any],
    prev_board: dict[str, Any] | None,
    portfolio: dict[str, Any] | None,
    alerts: dict[str, Any] | None,
    alert_state: dict[str, Any] | None,
    settings: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Ultra-fast (<30ms for 50 symbols) pure incremental quote enrichment.
    Avoids deep-copying klines/history; updates quotes, O(1) live technicals,
    O(1) dynamic valuations, portfolio diagnostics, and alerts + 4 idempotent
    needsFullRefresh checks.
    Returns: (board_out, alert_result)
    """
    cfg = settings if isinstance(settings, dict) else {}
    q_meta = quotes_bundle.get("meta") if isinstance(quotes_bundle, dict) and isinstance(quotes_bundle.get("meta"), dict) else {}
    now_dt = _parse_utc_dt(q_meta.get("generatedAtUtc")) or datetime.now(timezone.utc)
    now_iso = _iso_utc(now_dt)

    quotes_map = _extract_quotes_map(quotes_bundle)

    if not isinstance(prev_board, dict) or not prev_board.get("rows"):
        # Minimal board when prev_board missing; flags needsFullRefresh = True
        empty_board: dict[str, Any] = {
            "schemaVersion": SCHEMA_VERSION,
            "meta": dict(q_meta, generatedAtUtc=q_meta.get("generatedAtUtc") or now_iso),
            "fxRates": quotes_bundle.get("fxRates") if isinstance(quotes_bundle, dict) else None,
            "rows": [],
            "benchmarks": {},
            "klines": {},
            "portfolio": None,
            "factors": None,
            "alerts": {"activeAlerts": [], "newlyTriggered": [], "recentHistory": []},
        }
        alert_res = evaluate_alerts(empty_board, alerts, alert_state, mode="fast", now_utc=now_iso)
        alert_res["needsFullRefresh"] = True
        alert_res["fullRefreshReason"] = "MISSING_PREV_BOARD"
        return empty_board, alert_res

    # Shallow structural copy — zero deepcopy of large klines/fxHistory!
    board_out = dict(prev_board)
    prev_meta = prev_board.get("meta") if isinstance(prev_board.get("meta"), dict) else {}
    new_meta = dict(prev_meta)
    if q_meta.get("generatedAtUtc"):
        new_meta["generatedAtUtc"] = q_meta["generatedAtUtc"]
    if q_meta.get("generatedAtLocal"):
        new_meta["generatedAtLocal"] = q_meta["generatedAtLocal"]
    if isinstance(q_meta.get("sessions"), dict):
        merged_sess = dict(prev_meta.get("sessions") or {})
        merged_sess.update(q_meta["sessions"])
        new_meta["sessions"] = merged_sess
    board_out["meta"] = new_meta

    fx_rates = prev_board.get("fxRates")
    if isinstance(quotes_bundle, dict) and isinstance(quotes_bundle.get("fxRates"), dict):
        fx_rates = quotes_bundle["fxRates"]
        board_out["fxRates"] = fx_rates

    # Update benchmarks quotes if present
    if isinstance(prev_board.get("benchmarks"), dict):
        new_bench = dict(prev_board["benchmarks"])
        for b_sym, b_obj in new_bench.items():
            if b_sym in quotes_map and isinstance(b_obj, dict):
                nb = dict(b_obj)
                nb["quote"] = quotes_map[b_sym]
                new_bench[b_sym] = nb
        board_out["benchmarks"] = new_bench

    sessions = new_meta.get("sessions") if isinstance(new_meta.get("sessions"), dict) else {}
    new_rows: list[dict[str, Any]] = []
    rows_by_sym: dict[str, dict[str, Any]] = {}

    for old_row in prev_board["rows"]:
        if not isinstance(old_row, dict):
            continue
        sym = str(old_row.get("symbol") or "")
        new_q = quotes_map.get(sym)
        if new_q is None:
            new_rows.append(old_row)
            if sym:
                rows_by_sym[sym] = old_row
            continue

        row = dict(old_row)
        # Preserve prev quote fields that might be absent in lightweight quote ticks
        old_q = old_row.get("quote") if isinstance(old_row.get("quote"), dict) else {}
        merged_q = dict(old_q)
        for qk, qv in new_q.items():
            if qv is not None or qk == "extendedHours":
                merged_q[qk] = qv
        # Scale totalCap proportionally when a lightweight tick updates price without totalCap
        if new_q.get("totalCap") is None:
            old_p = _clean_float(old_q.get("price"))
            new_p = _clean_float(new_q.get("price"))
            old_cap = _clean_float(old_q.get("totalCap"))
            if old_p and new_p and old_cap and old_p > 1e-12:
                merged_q["totalCap"] = old_cap * (new_p / old_p)
        row["quote"] = merged_q

        mkt = str(row.get("market") or "").upper()
        sess_meta = sessions.get(mkt) if isinstance(sessions.get(mkt), dict) else None
        km = row.get("klineMeta") if isinstance(row.get("klineMeta"), dict) else {}
        last_bar_complete = bool(km.get("lastBarComplete", True))

        row["indicators"] = _update_live_indicators(
            old_row.get("indicators"), merged_q, row, sess_meta, last_bar_complete
        )
        row["fundamentalMetrics"] = _update_fast_valuation(
            old_row.get("fundamentalMetrics"), merged_q, fx_rates
        )

        new_rows.append(row)
        if sym:
            rows_by_sym[sym] = row

    board_out["rows"] = new_rows

    # Recompute portfolio diagnostics (O(P))
    board_out["portfolio"] = calc_portfolio_diagnostics(portfolio, rows_by_sym, fx_rates, cfg)

    # Evaluate alerts (fast mode) + 4 idempotent needsFullRefresh checks
    alert_result = evaluate_alerts(
        board_out,
        alerts,
        alert_state,
        mode="fast",
        now_utc=new_meta.get("generatedAtUtc") or now_iso,
    )
    needs_ref, ref_reason = _check_needs_full_refresh(
        quotes_bundle, prev_board, board_out, alerts, alert_state, cfg, now_dt
    )
    alert_result["needsFullRefresh"] = needs_ref
    alert_result["fullRefreshReason"] = ref_reason

    board_out["alerts"] = {
        "activeAlerts": alert_result["activeAlerts"],
        "newlyTriggered": alert_result["newlyTriggered"],
        "recentHistory": alert_result["nextAlertState"].get("history", [])[:50],
    }
    return board_out, alert_result
