"""
tests/test_analytics_v2.py — Comprehensive Unit & Golden Vector Suite for analytics.py (Agent B)
"""
from __future__ import annotations

import ast
import copy
from datetime import date, timedelta
import json
import math
import os
import sys
import time
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import analytics as an

FIXTURES_DIR = os.path.join(ROOT_DIR, "tests", "fixtures")
CONTRACTS_DIR = os.path.join(ROOT_DIR, "contracts")


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _make_bars(
    count: int = 300,
    start_date: date = date(2025, 1, 2),
    base_price: float = 100.0,
    drift: float = 0.0008,
    vol_amp: float = 0.012,
    phase: float = 0.0,
) -> list[dict]:
    bars: list[dict] = []
    cur = start_date
    p = base_price
    i = 0
    while len(bars) < count:
        if cur.weekday() < 5:
            ret = drift + vol_amp * math.sin(i * 0.19 + phase) + 0.004 * math.cos(i * 0.07 + phase)
            c = max(2.0, round(p * (1.0 + ret), 4)) if i > 0 else base_price
            o = round(p if i > 0 else base_price * 0.997, 4)
            sp = abs(c - o) + c * 0.008
            h = round(max(o, c) + 0.5 * sp, 4)
            lo = round(max(1.0, min(o, c) - 0.5 * sp), 4)
            v = round(1_500_000.0 * (1.0 + 0.35 * math.sin(i * 0.25 + phase)), 2)
            bars.append({
                "date": cur.isoformat(),
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
                "volume": v,
                "amount": round(v * c, 2),
                "turnover": round(v / 100_000_000.0 * 100.0, 4),
            })
            p = c
            i += 1
        cur += timedelta(days=1)
    return bars


def _sample_fx_rates() -> dict:
    return {
        "base": "USD",
        "asOfDate": "2026-12-31",
        "prevDate": "2026-12-30",
        "source": "frankfurter",
        "isStale": False,
        "matrix": {
            "USD": {"USD": 1.0, "CNY": 7.20, "HKD": 7.80},
            "CNY": {"CNY": 1.0, "USD": 1.0 / 7.20, "HKD": 7.80 / 7.20},
            "HKD": {"HKD": 1.0, "USD": 1.0 / 7.80, "CNY": 7.20 / 7.80},
        },
        "prevMatrix": {
            "USD": {"USD": 1.0, "CNY": 7.15, "HKD": 7.78},
            "CNY": {"CNY": 1.0, "USD": 1.0 / 7.15, "HKD": 7.78 / 7.15},
            "HKD": {"HKD": 1.0, "USD": 1.0 / 7.78, "CNY": 7.15 / 7.78},
        },
    }


class TestPurityAndContracts(unittest.TestCase):
    """AST purity audit + contract JSON schema integrity."""

    def test_analytics_pure_stdlib_zero_io_zero_network(self) -> None:
        src_path = os.path.join(ROOT_DIR, "analytics.py")
        with open(src_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=src_path)

        allowed_modules = {"__future__", "datetime", "math", "typing"}
        forbidden_calls = {"open", "exec", "eval", "__import__"}

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, allowed_modules, f"Forbidden import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                top = (node.module or "").split(".")[0]
                self.assertIn(top, allowed_modules, f"Forbidden from-import: {node.module}")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, forbidden_calls, f"Forbidden call: {node.func.id}")

    def test_four_contract_jsons_valid(self) -> None:
        files = [
            "indicator_contract_v2.json",
            "factor_contract_v2.json",
            "dca_algorithm_spec.json",
            "alert_rule_spec.json",
        ]
        for fname in files:
            doc = _load_json(os.path.join(CONTRACTS_DIR, fname))
            self.assertEqual(doc["schemaVersion"], "2.0")
            self.assertIn("owner", doc)


class TestChartIndicatorsAndSeedState(unittest.TestCase):
    """Golden verification of 6 chart indicators & Markov chartSeedState."""

    def test_golden_chart_indicators_and_seed_zero_drift(self) -> None:
        fx = _load_json(os.path.join(FIXTURES_DIR, "chart_indicators_golden.json"))
        full_bars = fx["fullBars"]
        trim_bars = fx["trimmedBars"]
        start_idx = fx["windowStartIndex"]

        seed = an.extract_chart_seed_state(full_bars, window_size=fx["windowSize"])
        self.assertIsNotNone(seed)
        self.assertEqual(seed["seedBarDate"], fx["chartSeedState"]["seedBarDate"])
        self.assertEqual(len(seed["recentHighs8"]), 8)
        self.assertEqual(len(seed["recentLows8"]), 8)
        self.assertEqual(len(seed["recentCloses19"]), 19)

        for profile in ("population", "sample"):
            full_res = an.calc_chart_indicators_series(full_bars, seed_state=None, boll_profile=profile)
            trim_res = an.calc_chart_indicators_series(trim_bars, seed_state=seed, boll_profile=profile)
            exp_trim = fx["expected"][profile]["seededTrimmed"]

            for key in ("sma5", "sma10", "sma20", "ema12", "ema26"):
                self.assertEqual(len(trim_res[key]), len(trim_bars))
                for i in range(len(trim_bars)):
                    self.assertAlmostEqual(trim_res[key][i], full_res[key][start_idx + i], delta=1e-12)
                    self.assertAlmostEqual(trim_res[key][i], exp_trim[key][i], delta=1e-12)

            # SMA60 exact from t=40 onward (19 prefix + 41 bars = 60)
            for i in range(40):
                self.assertIsNone(trim_res["sma60"][i])
            for i in range(40, len(trim_bars)):
                self.assertAlmostEqual(trim_res["sma60"][i], full_res["sma60"][start_idx + i], delta=1e-12)

            for sub in ("mid", "up", "low"):
                for i in range(len(trim_bars)):
                    self.assertAlmostEqual(trim_res["boll"][sub][i], full_res["boll"][sub][start_idx + i], delta=1e-12)

            for sub in ("dif", "dea", "hist"):
                for i in range(len(trim_bars)):
                    self.assertAlmostEqual(trim_res["macd"][sub][i], full_res["macd"][sub][start_idx + i], delta=1e-12)

            for sub in ("k", "d", "j"):
                for i in range(len(trim_bars)):
                    self.assertAlmostEqual(trim_res["kdj"][sub][i], full_res["kdj"][sub][start_idx + i], delta=1e-12)

            for sub in ("rsi6", "rsi12", "rsi14", "rsi24"):
                for i in range(len(trim_bars)):
                    self.assertAlmostEqual(trim_res["rsi"][sub][i], full_res["rsi"][sub][start_idx + i], delta=1e-12)

        # Verify population (ddof=0) vs sample (ddof=1) BOLL differs by exact sqrt(20/19) factor
        pop_b = fx["expected"]["population"]["full"]["boll"]
        smp_b = fx["expected"]["sample"]["full"]["boll"]
        pop_bw = pop_b["up"][-1] - pop_b["mid"][-1]
        smp_bw = smp_b["up"][-1] - smp_b["mid"][-1]
        self.assertAlmostEqual(smp_bw / pop_bw, math.sqrt(20.0 / 19.0), places=10)

    def test_unseeded_short_window_nulls_and_flat_kdj(self) -> None:
        fx = _load_json(os.path.join(FIXTURES_DIR, "chart_indicators_golden.json"))
        short_bars = fx["shortUnseededCase"]["bars"]
        out = an.calc_chart_indicators_series(short_bars, seed_state=None, boll_profile="population")

        self.assertTrue(all(v is None for v in out["sma5"][:4]))
        self.assertIsNotNone(out["sma5"][4])
        self.assertTrue(all(v is None for v in out["sma20"][:19]))
        self.assertIsNotNone(out["sma20"][19])
        self.assertTrue(all(v is None for v in out["rsi"]["rsi6"][:6]))
        self.assertIsNotNone(out["rsi"]["rsi6"][6])
        self.assertTrue(all(v is None for v in out["rsi"]["rsi14"][:14]))
        self.assertIsNotNone(out["rsi"]["rsi14"][14])
        self.assertTrue(all(v is None for v in out["rsi"]["rsi24"][:24]))
        self.assertIsNotNone(out["rsi"]["rsi24"][24])
        # Flat bar never produces NaN/None in KDJ
        self.assertTrue(all(v is not None and math.isfinite(v) for v in out["kdj"]["k"]))

    def test_empty_bars_and_minimal_seed_fallback(self) -> None:
        empty = an.calc_chart_indicators_series([])
        self.assertEqual(empty["sma5"], [])
        self.assertEqual(empty["macd"]["dif"], [])
        self.assertIsNone(an.extract_chart_seed_state(_make_bars(100), window_size=250))

        # Minimal seed without recentCloses19/recentHighs8 must still work cleanly
        bars = _make_bars(280)
        seed = an.extract_chart_seed_state(bars, 250)
        assert seed is not None
        minimal_seed = {
            "prevClose": seed["prevClose"],
            "ema": seed["ema"],
            "macdDea": seed["macdDea"],
            "kdj": seed["kdj"],
            "rsiRma": seed["rsiRma"],
        }
        out = an.calc_chart_indicators_series(bars[-250:], minimal_seed, "population")
        self.assertIsNotNone(out["ema12"][0])
        self.assertIsNotNone(out["rsi"]["rsi14"][0])
        self.assertIsNone(out["sma20"][0])  # no recentCloses19 prefix
        self.assertIsNotNone(out["sma20"][19])


class TestCore26TechnicalIndicators(unittest.TestCase):
    """Verify all 26 Core Technical Indicators & edge cases."""

    def test_calc_indicators_full_26_and_vwap_adjust_consistency(self) -> None:
        bars = _make_bars(300, base_price=120.0, drift=0.001)
        bench = _make_bars(300, base_price=4000.0, drift=0.0005, phase=0.5)
        # Deliberately set distorted unadjusted amount on qfq_geometric bars to verify VWAP ignores raw amount!
        for b in bars:
            b["amount"] = b["volume"] * b["close"] * 10.0

        sess = {"state": "OPEN", "elapsedMinutes": 120, "totalSessionMinutes": 240}
        ind = an.calc_indicators(
            bars,
            boll_profile="population",
            benchmark_bars=bench,
            session_meta=sess,
            adjust_method="qfq_geometric",
        )

        # Spot-check all 26 groups
        for k in (
            "sma5", "sma10", "sma20", "sma60", "sma120", "sma250",
            "ema12", "ema26", "ema50", "ema200", "maAlignment", "bias20", "bias250",
            "rsi6", "rsi12", "rsi14", "rsi24", "atr14", "atrPct",
            "obv", "obvMa20", "obvTrend", "vwap20", "vwapBiasPct",
            "volMa5", "volMa20", "volRatio5", "intradayVolRatio",
            "mfi14", "cmf20", "ret1d", "ret20d", "ret60d", "ret250d", "ret12mEx1m",
            "hv20", "hv60", "hv250", "downsideVol60",
            "high52w", "low52w", "pos52wPct", "ddFrom52wHighPct", "maxDd250Pct",
            "rs20", "rs60", "rs250", "beta60", "beta250", "corr60", "sharpe250",
        ):
            self.assertIsNotNone(ind[k], f"Expected non-null indicator: {k}")

        # VWAP20 must stay in adjusted price space (~close), NOT 10x raw amount!
        self.assertEqual(ind["vwapMethod"], "typical_price_adjusted")
        self.assertLess(abs(ind["vwapBiasPct"]), 25.0)

        # Intraday time-normalized vol ratio should be ~2x volRatio5 at 120/240 elapsed
        self.assertAlmostEqual(ind["intradayVolRatio"] / ind["volRatio5"], 2.0, delta=0.05)

        # DMI/ADX, Weekly, TechSummary
        self.assertIsNotNone(ind["dmi"]["adx14"])
        self.assertIsNotNone(ind["weekly"]["sma20"])
        self.assertIn(ind["mtfResonance"], ("BULL_RESONANCE", "BEAR_RESONANCE", "DIVERGENT", "NEUTRAL"))
        self.assertIsNotNone(ind["techSummary"]["score"])
        self.assertIn(ind["techSummary"]["rating"], ("STRONG_BUY", "BUY", "NEUTRAL", "SELL", "STRONG_SELL"))
        self.assertEqual(set(ind["techSummary"]["dimensions"].keys()), {"trend", "momentum", "volume", "volatility"})

        # Strict JSON hygiene (no NaN/Inf)
        json.dumps(ind, allow_nan=False)

    def test_bullish_divergence_detection(self) -> None:
        # Construct explicit double-bottom where price makes lower low while momentum improves
        bars = _make_bars(80, base_price=100.0, drift=0.0, vol_amp=0.002)
        # Steep drop to first low at idx=50, bounce to idx=62, gentler dip to slightly lower low at idx=75
        prices = [100.0] * 35
        # Steep selloff 35..50 -> low 72
        for k in range(16):
            prices.append(100.0 - k * 1.85)  # ends at 72.25
        # Bounce 51..62 -> 88
        for k in range(1, 13):
            prices.append(72.25 + k * 1.3)
        # Gentle drift down 63..75 -> 71.0 (lower low than 72.25, slower slope => higher RSI/MACD!)
        for k in range(1, 14):
            prices.append(87.85 - k * 1.3)
        # Slight rebound 76..79
        prices.extend([72.5, 73.5, 74.0, 74.5])
        for i, p in enumerate(prices):
            bars[i]["open"] = round(p, 4)
            bars[i]["close"] = round(p, 4)
            bars[i]["high"] = round(p * 1.005, 4)
            bars[i]["low"] = round(p * 0.995, 4)
        ind = an.calc_indicators(bars)
        self.assertTrue(ind["divergence"]["bullish"])
        self.assertEqual(ind["divergence"]["type"], "BULL")


class TestTierA28FundamentalsAndWarnings(unittest.TestCase):
    """Cross-market TTM, FX conversion, ADR totalCap, sector exemptions, negative base & warnings."""

    def test_hk_currency_mismatch_cny_to_hkd_and_cumulative_h1_ttm(self) -> None:
        fx = _sample_fx_rates()
        # HK:00700 reports in CNY, trades in HKD
        # H1 2026 = 120B, FY 2025 = 200B, H1 2025 = 100B => TTM NI = 120 + 200 - 100 = 220B CNY
        # FX CNY->HKD = 7.80 / 7.20 = 1.083333... => TTM NI in HKD = 238.3333B HKD
        # TotalCap = 4766.6667B HKD => PE_TTM = 20.00!
        cny_to_hkd = 7.80 / 7.20
        ni_ttm_cny = 220e9
        total_cap_hkd = ni_ttm_cny * cny_to_hkd * 20.0
        row = {
            "symbol": "HK:00700",
            "market": "HK",
            "assetType": "EQUITY",
            "sectorType": "NON_FINANCIAL",
            "currency": "HKD",
            "quote": {"price": 500.0, "currency": "HKD", "totalCap": total_cap_hkd},
            "klineMeta": {"adjustMethod": "qfq_geometric", "count": 500},
            "fundamentals": {
                "accountingStandard": "IFRS",
                "reportCurrency": "CNY",
                "currencyMismatchWithQuote": True,
                "history": [
                    {"reportDate": "2022-12-31", "periodType": "FY", "isCumulative": True, "revenue": 550e9, "netIncome": 115e9, "totalEquity": 720e9, "totalAssets": 1500e9},
                    {"reportDate": "2023-12-31", "periodType": "FY", "isCumulative": True, "revenue": 609e9, "netIncome": 150e9, "totalEquity": 800e9, "totalAssets": 1580e9},
                    {"reportDate": "2024-12-31", "periodType": "FY", "isCumulative": True, "revenue": 660e9, "netIncome": 180e9, "totalEquity": 900e9, "totalAssets": 1680e9},
                    {"reportDate": "2025-06-30", "periodType": "H1", "isCumulative": True, "revenue": 340e9, "grossProfit": 170e9, "operatingIncome": 110e9, "netIncome": 100e9, "ebitda": 130e9, "operatingCashFlow": 115e9, "capex": -20e9, "dividendsPaid": 15e9, "rdExpense": 35e9, "totalEquity": 960e9, "totalAssets": 1720e9, "totalLiabilities": 760e9, "cashAndEquivalents": 300e9, "totalDebt": 250e9, "currentAssets": 500e9, "currentLiabilities": 350e9},
                    {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 700e9, "grossProfit": 360e9, "operatingIncome": 230e9, "netIncome": 200e9, "ebitda": 270e9, "operatingCashFlow": 240e9, "capex": -40e9, "dividendsPaid": 32e9, "rdExpense": 72e9, "totalEquity": 1000e9, "totalAssets": 1800e9, "totalLiabilities": 800e9, "cashAndEquivalents": 340e9, "totalDebt": 240e9, "currentAssets": 540e9, "currentLiabilities": 360e9},
                    {"reportDate": "2026-06-30", "noticeDate": "2026-08-14", "periodType": "H1", "isCumulative": True, "revenue": 380e9, "grossProfit": 200e9, "operatingIncome": 135e9, "netIncome": 120e9, "deductedNetIncome": 118e9, "ebitda": 155e9, "operatingCashFlow": 135e9, "capex": -25e9, "dividendsPaid": 20e9, "rdExpense": 40e9, "totalEquity": 1040e9, "totalAssets": 1880e9, "totalLiabilities": 840e9, "cashAndEquivalents": 360e9, "totalDebt": 230e9, "currentAssets": 580e9, "currentLiabilities": 370e9},
                ],
            },
        }
        fm = an.calc_fundamental_metrics(row, fx)
        self.assertEqual(fm["ttmMethod"], "CUMULATIVE_YTD_BRIDGE")
        self.assertTrue(fm["currencyMismatchWithQuote"])
        self.assertAlmostEqual(fm["peTtm"], 20.0, places=2)
        self.assertAlmostEqual(fm["earningsYieldPct"], 5.0, places=2)
        # Avg equity = (1040 + 960) / 2 = 1000B => ROE = 220 / 1000 * 100 = 22.0%
        self.assertAlmostEqual(fm["roeTtmPct"], 22.0, places=2)
        self.assertIsNotNone(fm["revenueCagr3yPct"])
        self.assertIsNotNone(fm["netIncomeCagr3yPct"])
        self.assertGreater(fm["dataCoveragePct"], 90.0)
        codes = [w["code"] for w in fm["qualityWarnings"]]
        self.assertIn("REPORT_QUOTE_CURRENCY_MISMATCH", codes)

    def test_us_standalone_4q_and_adr_total_cap_protection(self) -> None:
        fx = _sample_fx_rates()
        # US:BABA ADR: 1 ADS = 8 ordinary shares; EPS per ordinary share would mislead if multiplied naively
        # Using totalCap ($200B) / (100B CNY * (1/7.20)) = 200 / 13.8889 = 14.40!
        row = {
            "symbol": "US:BABA",
            "market": "US",
            "assetType": "ADR",
            "isADR": True,
            "sectorType": "NON_FINANCIAL",
            "currency": "USD",
            "quote": {"price": 100.0, "currency": "USD", "totalCap": 200e9},
            "klineMeta": {"adjustMethod": "qfq_geometric", "count": 500},
            "fundamentals": {
                "accountingStandard": "US_GAAP",
                "reportCurrency": "CNY",
                "history": [
                    {"reportDate": "2025-09-30", "periodType": "Q2", "isCumulative": False, "revenue": 230e9, "netIncome": 22e9, "dps": 0.5, "totalEquity": 1000e9, "totalAssets": 1700e9},
                    {"reportDate": "2025-12-31", "periodType": "Q3", "isCumulative": False, "revenue": 280e9, "netIncome": 30e9, "dps": 0.5, "totalEquity": 1020e9, "totalAssets": 1750e9},
                    {"reportDate": "2026-03-31", "periodType": "Q4", "isCumulative": False, "revenue": 220e9, "netIncome": 20e9, "dps": 0.5, "totalEquity": 1040e9, "totalAssets": 1780e9},
                    {"reportDate": "2026-06-30", "periodType": "Q1", "isCumulative": False, "revenue": 250e9, "netIncome": 28e9, "dps": 0.5, "totalEquity": 1080e9, "totalAssets": 1820e9},
                ],
            },
        }
        fm = an.calc_fundamental_metrics(row, fx)
        self.assertEqual(fm["ttmMethod"], "SUM_4Q")
        self.assertEqual(fm["valuationBasis"], "TOTAL_CAP_ADR_SAFE")
        self.assertAlmostEqual(fm["peTtm"], 14.40, places=2)
        # ADR must NOT fall back to price / ordinary dps when dividendsPaid absent
        self.assertIsNone(fm["dividendYieldPct"])

    def test_bank_etf_exemptions_and_negative_base_growth_tags(self) -> None:
        fx = _sample_fx_rates()
        # BANK row with turnaround netIncome (-5B -> +10B)
        bank_row = {
            "symbol": "SH:600036",
            "market": "CN",
            "assetType": "EQUITY",
            "sectorType": "BANK",
            "currency": "CNY",
            "quote": {"price": 40.0, "currency": "CNY", "totalCap": 1000e9},
            "fundamentals": {
                "reportCurrency": "CNY",
                "history": [
                    {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 320e9, "grossProfit": 200e9, "netIncome": -5e9, "totalEquity": 950e9, "totalAssets": 11000e9, "totalLiabilities": 10050e9, "operatingCashFlow": 50e9, "freeCashFlow": 45e9, "currentAssets": 100e9, "currentLiabilities": 90e9},
                    {"reportDate": "2026-12-31", "periodType": "FY", "isCumulative": True, "revenue": 340e9, "grossProfit": 210e9, "netIncome": 10e9, "totalEquity": 1000e9, "totalAssets": 11500e9, "totalLiabilities": 10500e9, "operatingCashFlow": 60e9, "freeCashFlow": 55e9, "currentAssets": 110e9, "currentLiabilities": 95e9},
                ],
            },
        }
        fm_bank = an.calc_fundamental_metrics(bank_row, fx)
        self.assertEqual(fm_bank["exemptProfile"], "BANK")
        for m in ("grossMarginPct", "currentRatio", "evEbitda", "roicPct", "fcfYieldPct", "pcfTtm", "ocfToNetIncome"):
            self.assertIsNone(fm_bank[m], f"BANK should exempt {m}")
            self.assertIn(m, fm_bank["exemptMetrics"])
        self.assertIsNotNone(fm_bank["pb"])
        self.assertIsNotNone(fm_bank["roeTtmPct"])
        self.assertIsNone(fm_bank["netIncomeYoyPct"])
        self.assertEqual(fm_bank["netIncomeYoyTag"], "TURNAROUND")

        # ETF exemption
        etf_row = {
            "symbol": "SH:510300",
            "market": "CN",
            "assetType": "ETF",
            "sectorType": "NON_FINANCIAL",
            "currency": "CNY",
            "quote": {"price": 4.2, "currency": "CNY"},
            "etfMeta": {"aum": 300e9, "trackingIndex": "IDX:SH000300", "dividendYieldTtm": 2.45},
        }
        fm_etf = an.calc_fundamental_metrics(etf_row, fx)
        self.assertEqual(fm_etf["status"], "exempt")
        self.assertEqual(fm_etf["exemptProfile"], "ETF")
        self.assertAlmostEqual(fm_etf["dividendYieldPct"], 2.45, places=2)
        self.assertIsNone(fm_etf["peTtm"])

    def test_kline_adjustment_quality_warning_matrix(self) -> None:
        fx = _sample_fx_rates()
        bad_qfq_bars = [{"date": "2026-01-02", "open": 1.0, "high": 1.2, "low": -0.5, "close": 0.8, "volume": 100}]
        row_qfq = {"symbol": "SH:600000", "market": "CN", "assetType": "ETF", "klineMeta": {"adjustMethod": "qfq_raw", "count": 1}}
        fm1 = an.calc_fundamental_metrics(row_qfq, fx, bad_qfq_bars)
        self.assertIn("QFQ_NON_POSITIVE_PRICE", [w["code"] for w in fm1["qualityWarnings"]])

        split_bars = [
            {"date": "2026-01-02", "open": 200.0, "high": 202.0, "low": 198.0, "close": 200.0, "volume": 100},
            {"date": "2026-01-03", "open": 100.0, "high": 102.0, "low": 98.0, "close": 100.0, "volume": 200},
        ]
        row_unadj = {"symbol": "US:NVDA", "market": "US", "assetType": "ETF", "klineMeta": {"adjustMethod": "unadjusted", "count": 2}}
        fm2 = an.calc_fundamental_metrics(row_unadj, fx, split_bars)
        codes2 = [w["code"] for w in fm2["qualityWarnings"]]
        self.assertIn("UNADJUSTED_KLINE", codes2)
        self.assertIn("SUSPECTED_UNADJUSTED_SPLIT", codes2)


class TestSixFactorsAndSliderGolden(unittest.TestCase):
    """6-factor within-market Z-score, N<15 gate, MAD robustness, and slider golden vectors."""

    def test_factor_slider_golden_and_sample_gate(self) -> None:
        fx = _load_json(os.path.join(FIXTURES_DIR, "factor_slider_golden.json"))
        self.assertEqual(fx["clusterKeys"], ["value", "quality", "growth", "momentum", "lowVol", "priceVol"])
        self.assertTrue(fx["sampleGateTests"]["CN"]["backtestEligible"])
        self.assertEqual(fx["sampleGateTests"]["CN"]["sampleSize"], 16)
        self.assertFalse(fx["sampleGateTests"]["HK"]["backtestEligible"])
        self.assertEqual(fx["sampleGateTests"]["HK"]["sampleSize"], 5)
        self.assertEqual(fx["sampleGateTests"]["HK"]["sampleWarning"], "MARKET_SAMPLE_LT_15_DESCRIPTIVE_ONLY")

        for preset in fx["weightPresets"]:
            res = an.recompute_factor_composite(fx["items"], preset["weights"])
            exp = preset["expected"]
            self.assertEqual(res["rankingsAll"], exp["rankingsAll"])
            for got_it, exp_it in zip(res["items"], exp["items"]):
                self.assertEqual(got_it["symbol"], exp_it["symbol"])
                self.assertEqual(got_it["withinMarketRank"], exp_it["withinMarketRank"])
                if exp_it["compositeScore"] is None:
                    self.assertIsNone(got_it["compositeScore"])
                else:
                    self.assertAlmostEqual(got_it["compositeScore"], exp_it["compositeScore"], delta=1e-9)
                    self.assertAlmostEqual(got_it["withinMarketPctRank"], exp_it["withinMarketPctRank"], delta=1e-9)

    def test_mad_outlier_winsorization_and_etf_exclusion(self) -> None:
        rows = [
            {"symbol": f"US:S{i}", "market": "US", "assetType": "EQUITY", "sectorType": "NON_FINANCIAL",
             "fundamentalMetrics": {"roeTtmPct": 10.0 + i * 2.0}, "indicators": {"ret20d": 1.0 + i}}
            for i in range(6)
        ]
        # Extreme outlier ROE = 5000%
        rows.append({
            "symbol": "US:OUTLIER", "market": "US", "assetType": "EQUITY", "sectorType": "NON_FINANCIAL",
            "fundamentalMetrics": {"roeTtmPct": 5000.0}, "indicators": {"ret20d": 500.0},
        })
        # ETF must be excluded from equity cross-section
        rows.append({
            "symbol": "US:SPY", "market": "US", "assetType": "ETF", "sectorType": "NON_FINANCIAL",
            "fundamentalMetrics": {}, "indicators": {"ret20d": 5.0},
        })
        summary, rmap = an.calc_factor_scores(rows)
        self.assertEqual(summary["markets"]["US"]["sampleSize"], 7)
        self.assertFalse(summary["markets"]["US"]["backtestEligible"])
        self.assertFalse(rmap["US:SPY"]["eligible"])
        # Because of MAD winsorization, non-outliers retain meaningful spread (not crushed to identical -0.37)
        q_zs = [rmap[f"US:S{i}"]["clusters"]["quality"]["z"] for i in range(6)]
        self.assertGreater(max(q_zs) - min(q_zs), 1.0)


class TestDcaAndFxAttributionGolden(unittest.TestCase):
    """Multi-market Smart ETF DCA + Lump-Sum + Zero-Residual 3-Term FX Attribution."""

    def test_dca_golden_vectors_and_fx_attribution(self) -> None:
        fx = _load_json(os.path.join(FIXTURES_DIR, "dca_golden_vectors.json"))
        base_series = fx["series"]

        for case in fx["cases"]:
            ser = case.get("seriesOverride", base_series)
            p = case["params"]
            if case["type"] == "dca":
                res = an.run_dca_backtest(
                    ser,
                    amount=p["amount"],
                    frequency=p["frequency"],
                    years=p["years"],
                    strategy=p["strategy"],
                    fee_rate=p["feeRate"],
                )
            else:
                res = an.run_lump_sum(
                    ser,
                    total_amount=p["totalAmount"],
                    years=p["years"],
                    fee_rate=p["feeRate"],
                )
            exp = case["expected"]
            for k in ("startDate", "endDate", "buyCount"):
                self.assertEqual(res[k], exp[k], f"{case['id']} mismatch on {k}")
            for k in (
                "invested", "finalValue", "profit", "returnPct", "xirrPct",
                "twrrPct", "maxDD_TWRR", "maxDD_Account", "sharpe", "calmar",
                "shares", "avgCost", "totalFee",
            ):
                if exp[k] is None:
                    self.assertIsNone(res[k], f"{case['id']} {k} expected None")
                else:
                    self.assertAlmostEqual(res[k], exp[k], delta=1e-6, msg=f"{case['id']} mismatch on {k}")

        # Verify zero-residual 3-term FX attribution
        for vec in fx["fxAttributionVectors"]:
            inp = vec["input"]
            got = an.calc_fx_attribution(
                inp["startPrice"], inp["endPrice"], inp["startFx"], inp["endFx"], inp["quantity"]
            )
            self.assertLess(abs(got["returnResidualPct"]), 1e-12)
            self.assertLess(abs(got["pnlResidualBase"]), 1e-9)
            self.assertAlmostEqual(
                got["assetReturnPct"] + got["fxReturnPct"] + got["crossTermPct"],
                got["totalReturnPct"],
                delta=1e-12,
            )
            self.assertAlmostEqual(
                got["assetPnlBase"] + got["fxPnlBase"] + got["crossPnlBase"],
                got["totalPnlBase"],
                delta=1e-9,
            )

    def test_epoch_day_and_weekly_alignment(self) -> None:
        self.assertEqual(an.epoch_day("1970-01-01"), 0)
        # 1970-01-05 is Monday -> (4 - 4) // 7 == 0; 1970-01-11 is Sunday -> (10 - 4) // 7 == 0; 1970-01-12 Monday -> 1
        self.assertEqual((an.epoch_day("1970-01-05") - 4) // 7, 0)
        self.assertEqual((an.epoch_day("1970-01-11") - 4) // 7, 0)
        self.assertEqual((an.epoch_day("1970-01-12") - 4) // 7, 1)


class TestCrossCurrencyPortfolioDiagnostics(unittest.TestCase):
    """Regular-session valuation, extendedHoursOverlay, prevMatrix daily FX decomposition, HHI & concentration."""

    def test_portfolio_regular_session_ext_overlay_and_prev_matrix_fx(self) -> None:
        fx = _sample_fx_rates()
        rows_by_sym = {
            "SH:600519": {
                "symbol": "SH:600519", "name": "贵州茅台", "market": "CN", "assetType": "EQUITY",
                "industry": "白酒", "currency": "CNY",
                "quote": {"price": 1520.0, "prevClose": 1500.0, "currency": "CNY", "boardLot": 100, "extendedHours": None},
            },
            "HK:00700": {
                "symbol": "HK:00700", "name": "腾讯控股", "market": "HK", "assetType": "EQUITY",
                "industry": "互联网", "currency": "HKD",
                "quote": {"price": 420.0, "prevClose": 410.0, "currency": "HKD", "boardLot": 100, "extendedHours": None},
            },
            "US:AAPL": {
                "symbol": "US:AAPL", "name": "苹果", "market": "US", "assetType": "EQUITY",
                "industry": "消费电子", "currency": "USD",
                "quote": {
                    "price": 230.0, "prevClose": 225.0, "currency": "USD", "boardLot": 1,
                    "extendedHours": {"session": "POST", "price": 235.0, "change": 5.0, "pct": 2.17, "time": "2026-12-31 18:00:00", "source": "yahoo"},
                },
            },
        }
        portfolio = {
            "schemaVersion": 2,
            "baseCurrency": "CNY",
            "cash": {"CNY": 50000.0, "USD": 10000.0},
            "positions": [
                {"symbol": "SH:600519", "shares": 100, "avgCost": 1400.0, "currency": "CNY", "targetWeightPct": 40.0},
                {"symbol": "HK:00700", "shares": 200, "avgCost": 360.0, "currency": "HKD", "targetWeightPct": 20.0},
                {"symbol": "US:AAPL", "shares": 100, "avgCost": 200.0, "currency": "USD", "targetWeightPct": 30.0},
            ],
        }
        pf = an.calc_portfolio_diagnostics(portfolio, rows_by_sym, fx)
        assert pf is not None

        # Primary valuation must use regular price 230.0, NOT post-market 235.0!
        aapl_pos = next(p for p in pf["positions"] if p["symbol"] == "US:AAPL")
        self.assertAlmostEqual(aapl_pos["marketValueNative"], 23000.0, places=2)
        self.assertAlmostEqual(aapl_pos["marketValueBase"], 23000.0 * 7.20, places=2)

        # Daily 3-term zero-residual FX attribution check on US:AAPL (prevClose=225, price=230, fxPrev=7.15, fxNow=7.20)
        self.assertAlmostEqual(
            aapl_pos["dayPnlAssetBase"] + aapl_pos["dayPnlFxBase"] + aapl_pos["dayPnlCrossBase"],
            aapl_pos["dayPnlTotalBase"],
            delta=0.02,
        )
        self.assertAlmostEqual(aapl_pos["dayPnlAssetBase"], 100 * 5.0 * 7.15, places=2)
        self.assertAlmostEqual(aapl_pos["dayPnlFxBase"], 100 * 225.0 * 0.05, places=2)
        self.assertAlmostEqual(aapl_pos["dayPnlCrossBase"], 100 * 5.0 * 0.05, places=2)

        # Portfolio-level daily PnL sums cleanly
        s = pf["summary"]
        self.assertAlmostEqual(
            s["dayPnlAssetBase"] + s["dayPnlFxBase"] + s["dayPnlCrossBase"],
            s["dayPnlTotalBase"],
            delta=0.05,
        )

        # Extended hours overlay strictly captures +$5 * 100 * 7.20 = +3600 CNY
        ext = pf["extendedHoursOverlay"]
        self.assertTrue(ext["hasExtendedData"])
        self.assertEqual(ext["activeCount"], 1)
        self.assertAlmostEqual(ext["totalDeltaBase"], 3600.0, places=2)

        # Concentration & HHI
        self.assertGreater(pf["concentration"]["hhi"], 3000.0)
        self.assertGreater(pf["concentration"]["effectiveN"], 1.0)
        self.assertTrue(any(w["code"] == "HIGH_HHI" for w in pf["riskWarnings"]))
        self.assertEqual(len(pf["rebalanceSuggestions"]), 3)

        # Redacted portfolio=None -> None
        self.assertIsNone(an.calc_portfolio_diagnostics(None, rows_by_sym, fx))


class TestAlertEvaluatorGoldenAndAllCategories(unittest.TestCase):
    """Verify alerts_state_golden.json + all 5 categories + debounce/cooldown/idempotency."""

    def test_alerts_state_golden_and_refresh_conditions(self) -> None:
        fx = _load_json(os.path.join(FIXTURES_DIR, "alerts_state_golden.json"))
        self.assertEqual(len(fx["steps"]), 5)
        self.assertEqual(len(fx["needsFullRefreshCases"]), 5)

        # Re-verify Step 1 & Step 2 wildcard isolation directly
        cfg = fx["alertsConfig"]
        b1 = {
            "meta": {"generatedAtUtc": "2027-01-04T02:00:00Z", "sessions": {"CN": {"localDate": "2027-01-04", "state": "OPEN"}}},
            "rows": [
                {"symbol": "US:AAPL", "name": "苹果", "market": "US", "assetType": "EQUITY",
                 "quote": {"price": 241.0, "prevClose": 235.0, "pct": 2.55}, "indicators": {"rsi6": 55.0, "live": {}}, "announcements": {"items": []}},
                {"symbol": "SH:600519", "name": "贵州茅台", "market": "CN", "assetType": "EQUITY",
                 "quote": {"price": 1550.0, "prevClose": 1500.0, "pct": 3.5}, "indicators": {"rsi6": 82.0, "live": {}}, "announcements": {"items": []}},
                {"symbol": "HK:00700", "name": "腾讯控股", "market": "HK", "assetType": "EQUITY",
                 "quote": {"price": 430.0, "prevClose": 415.0, "pct": 1.5}, "indicators": {"rsi6": 60.0, "live": {}},
                 "announcements": {"items": [{"id": "hk_ann_1", "date": "2027-01-04", "category": "DIVIDEND_BUYBACK", "title": "Share Buyback", "titleZh": "股份回购"}]}},
            ],
        }
        r1 = an.evaluate_alerts(b1, cfg, {}, mode="full", now_utc="2027-01-04T02:00:00Z")
        self.assertEqual(sorted(x["stateKey"] for x in r1["newlyTriggered"]), fx["steps"][0]["newlyTriggeredKeys"])

    def test_all_five_categories_and_trigger_modes(self) -> None:
        board = {
            "meta": {"generatedAtUtc": "2027-01-10T03:00:00Z"},
            "calendarEvents": [
                {"symbol": "US:AAPL", "category": "EARNINGS", "date": "2027-01-14"},
                {"symbol": "US:AAPL", "category": "EX_DIVIDEND", "date": "2027-01-12"},
            ],
            "rows": [{
                "symbol": "US:AAPL", "name": "苹果", "market": "US", "assetType": "EQUITY",
                "quote": {"price": 250.0, "prevClose": 235.0, "pct": 6.38, "turnover": 5.5},
                "indicators": {
                    "sma20": 240.0, "high52w": 248.0, "low52w": 170.0,
                    "amplitudePct": 7.2, "intradayVolRatio": 2.8,
                    "maCrosses": {"20": "UP"},
                    "macd": {"signal": "GOLDEN_CROSS"},
                    "kdj": {"j": 105.0, "signal": "GOLDEN_CROSS"},
                    "boll": {"up": 246.0, "low": 220.0, "pctB": 1.15},
                    "rsi6": 85.0, "rsi14": 76.0, "rsi24": 68.0,
                    "ddFrom52wHighPct": -22.0, "bias250": -12.5,
                    "divergence": {"bullish": True, "bearish": False, "type": "BULL", "basis": "RSI14"},
                    "mtfResonance": "BULL_RESONANCE", "prevMtfResonance": "NEUTRAL",
                    "live": {"amplitudePct": 7.2, "intradayVolRatio": 2.8, "bollPctB": 1.15, "ddFrom52wHighPct": -22.0, "bias250": -12.5},
                },
                "fundamentalMetrics": {"reportDate": "2026-12-31", "noticeDate": "2027-01-09"},
                "announcements": {"items": [{"id": "a1", "date": "2027-01-09", "category": "EARNINGS", "title": "Q4 Earnings Release", "titleZh": "四季度业绩发布"}]},
            }],
        }
        rules = [
            {"id": "p1", "enabled": True, "symbol": "US:AAPL", "category": "price", "ruleType": "cross_above", "params": {"threshold": 245.0}, "triggerMode": "edge"},
            {"id": "p2", "enabled": True, "symbol": "US:AAPL", "category": "price", "ruleType": "break_52w_high", "params": {}, "triggerMode": "once"},
            {"id": "i1", "enabled": True, "symbol": "US:AAPL", "category": "intraday", "ruleType": "amplitude_gte", "params": {"threshold": 5.0}, "triggerMode": "level", "cooldownMinutes": 30},
            {"id": "i2", "enabled": True, "symbol": "US:AAPL", "category": "intraday", "ruleType": "intraday_vol_ratio_gte", "params": {"threshold": 2.0}},
            {"id": "i3", "enabled": True, "symbol": "US:AAPL", "category": "intraday", "ruleType": "turnover_gte", "params": {"threshold": 5.0}},
            {"id": "t1", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "macd_golden_cross", "params": {}},
            {"id": "t2", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "kdj_golden_cross", "params": {}},
            {"id": "t3", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "price_cross_ma_up", "params": {"period": 20}},
            {"id": "t4", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "boll_break_up", "params": {}},
            {"id": "t5", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "divergence_bull", "params": {}},
            {"id": "t6", "enabled": True, "symbol": "US:AAPL", "category": "technical", "ruleType": "mtf_resonance_change", "params": {"target": "BULL_RESONANCE"}},
            {"id": "e1", "enabled": True, "symbol": "US:AAPL", "category": "extreme", "ruleType": "rsi_gte", "params": {"period": 14, "threshold": 70.0}},
            {"id": "e2", "enabled": True, "symbol": "US:AAPL", "category": "extreme", "ruleType": "kdj_j_gte", "params": {"threshold": 100.0}},
            {"id": "e3", "enabled": True, "symbol": "US:AAPL", "category": "extreme", "ruleType": "boll_pctb_gte", "params": {"threshold": 1.0}},
            {"id": "e4", "enabled": True, "symbol": "US:AAPL", "category": "extreme", "ruleType": "dd_from_52w_lte", "params": {"threshold": -20.0}},
            {"id": "e5", "enabled": True, "symbol": "US:AAPL", "category": "extreme", "ruleType": "dca_ma250_bias_lte", "params": {"threshold": -10.0}},
            {"id": "v1", "enabled": True, "symbol": "US:AAPL", "category": "event", "ruleType": "earnings_within_days", "params": {"days": 7}},
            {"id": "v2", "enabled": True, "symbol": "US:AAPL", "category": "event", "ruleType": "ex_dividend_soon", "params": {"days": 7}},
            {"id": "v3", "enabled": True, "symbol": "US:AAPL", "category": "event", "ruleType": "new_financial_report", "params": {"withinDays": 3}},
            {"id": "v4", "enabled": True, "symbol": "US:AAPL", "category": "event", "ruleType": "announcement_keyword", "params": {"keywords": ["业绩"]}},
        ]
        res = an.evaluate_alerts(board, {"rules": rules, "globalCooldownMinutes": 60}, {}, mode="full", now_utc="2027-01-10T03:00:00Z")
        fired_ids = {x["ruleId"] for x in res["newlyTriggered"]}
        self.assertEqual(fired_ids, {r["id"] for r in rules})

        # Verify 'once' never fires again even after condition resets and returns, while 'level' fires after cooldown
        st1 = res["nextAlertState"]
        res_40m = an.evaluate_alerts(board, {"rules": rules, "globalCooldownMinutes": 60}, st1, mode="fast", now_utc="2027-01-10T03:40:00Z")
        fired_40m = {x["ruleId"] for x in res_40m["newlyTriggered"]}
        self.assertIn("i1", fired_40m)      # level mode with 30m cooldown fired at +40m!
        self.assertNotIn("p2", fired_40m)   # once mode must NOT refire!


class TestEndToEndAndPerformance50Symbols(unittest.TestCase):
    """End-to-end enrich_full + enrich_quotes_fast (50 symbols < 30ms red line) + immutability."""

    def _build_50_symbol_board(self) -> tuple[dict, dict, dict, dict]:
        markets = [("CN", "SH", "CNY", "IDX:SH000300", 20), ("HK", "HK", "HKD", "IDX:HKHSI", 15), ("US", "US", "USD", "IDX:USSPX", 15)]
        klines: dict[str, list[dict]] = {
            "IDX:SH000300": _make_bars(300, base_price=3900.0, drift=0.0004, phase=0.1),
            "IDX:HKHSI": _make_bars(300, base_price=19500.0, drift=0.0003, phase=0.2),
            "IDX:USSPX": _make_bars(300, base_price=5800.0, drift=0.0006, phase=0.3),
        }
        rows: list[dict] = []
        idx = 0
        for mkt, exch, ccy, bench, cnt in markets:
            for j in range(cnt):
                if mkt == "CN":
                    sym = f"SH:600{100 + j:03d}"
                    btype = "MAIN"
                elif mkt == "HK":
                    sym = f"HK:{700 + j:05d}"
                    btype = "HK_MAIN"
                else:
                    sym = f"US:STK{j:02d}"
                    btype = "US_REGULAR"
                bars = _make_bars(300, base_price=50.0 + idx * 3.0, drift=0.0005 * ((idx % 5) - 1), phase=idx * 0.2)
                klines[sym] = bars
                last_c = bars[-1]["close"]
                prev_c = bars[-2]["close"]
                is_etf = (j == cnt - 1)
                is_bank = (j == 0 and not is_etf)
                rows.append({
                    "symbol": sym,
                    "name": f"Stock_{idx}",
                    "group": mkt,
                    "market": mkt,
                    "exchange": exch,
                    "assetType": "ETF" if is_etf else "EQUITY",
                    "sectorType": "BANK" if is_bank else "NON_FINANCIAL",
                    "industry": "Bank" if is_bank else f"Ind_{j % 4}",
                    "boardType": btype,
                    "isST": False,
                    "isADR": False,
                    "currency": ccy,
                    "benchmarkSymbol": bench,
                    "quote": {
                        "price": last_c, "prevClose": prev_c, "open": bars[-1]["open"],
                        "high": bars[-1]["high"], "low": bars[-1]["low"],
                        "change": round(last_c - prev_c, 4),
                        "pct": round((last_c / prev_c - 1.0) * 100.0, 2),
                        "volume": bars[-1]["volume"], "amount": bars[-1]["amount"],
                        "currency": ccy, "boardLot": 100 if mkt != "US" else 1,
                        "turnover": 0.8 + (j % 5) * 0.3, "totalCap": 100e9 + idx * 5e9,
                        "extendedHours": {"session": "POST", "price": round(last_c * 1.01, 4), "change": round(last_c * 0.01, 4), "pct": 1.0, "time": "17:00", "source": "yahoo"} if (mkt == "US" and j == 1) else None,
                    },
                    "klineMeta": {"adjustMethod": "qfq_geometric", "count": 300, "endDate": bars[-1]["date"], "lastBarComplete": True, "isStale": False},
                    "fundamentals": {
                        "status": "ok", "accountingStandard": "IFRS", "reportCurrency": ccy, "currencyMismatchWithQuote": False,
                        "history": [
                            {"reportDate": "2024-12-31", "periodType": "FY", "isCumulative": True, "revenue": 40e9, "grossProfit": 18e9, "operatingIncome": 8e9, "netIncome": 6e9 + j * 0.4e9, "ebitda": 10e9, "operatingCashFlow": 7e9, "capex": -1.5e9, "dividendsPaid": 2e9, "totalEquity": 50e9, "totalAssets": 120e9, "totalLiabilities": 70e9, "cashAndEquivalents": 15e9, "totalDebt": 20e9, "currentAssets": 35e9, "currentLiabilities": 20e9},
                            {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 45e9 + j * 1e9, "grossProfit": 21e9, "operatingIncome": 9.5e9, "netIncome": 7e9 + j * 0.5e9, "ebitda": 11.5e9, "operatingCashFlow": 8.2e9, "capex": -1.6e9, "dividendsPaid": 2.4e9, "totalEquity": 56e9, "totalAssets": 130e9, "totalLiabilities": 74e9, "cashAndEquivalents": 18e9, "totalDebt": 19e9, "currentAssets": 40e9, "currentLiabilities": 21e9},
                        ],
                    },
                    "announcements": {"status": "ok", "items": []},
                })
                idx += 1

        board = {
            "schemaVersion": "2.0",
            "meta": {
                "generatedAtUtc": "2026-12-31T08:00:00Z",
                "sessions": {
                    "CN": {"localDate": "2026-12-31", "state": "OPEN", "elapsedMinutes": 120, "totalSessionMinutes": 240},
                    "HK": {"localDate": "2026-12-31", "state": "OPEN", "elapsedMinutes": 180, "totalSessionMinutes": 330},
                    "US": {"localDate": "2026-12-31", "state": "CLOSED", "elapsedMinutes": 390, "totalSessionMinutes": 390},
                },
            },
            "fxRates": _sample_fx_rates(),
            "benchmarks": {k: {"symbol": k, "quote": {"price": v[-1]["close"]}} for k, v in klines.items() if k.startswith("IDX:")},
            "rows": rows,
            "klines": klines,
            "dca": {"defaultSymbol": "SH:600119", "candidates": ["SH:600119", "HK:00714", "US:STK14"], "series": {}},
        }
        portfolio = {
            "schemaVersion": 2,
            "baseCurrency": "CNY",
            "cash": {"CNY": 100000.0, "HKD": 50000.0, "USD": 15000.0},
            "positions": [
                {"symbol": rows[i]["symbol"], "shares": 100, "avgCost": rows[i]["quote"]["price"] * 0.9, "currency": rows[i]["currency"]}
                for i in range(0, 50, 5)
            ],
        }
        alerts = {
            "schemaVersion": 2,
            "globalCooldownMinutes": 60,
            "rules": [
                {"id": "w_pct_up", "enabled": True, "symbol": "*", "category": "intraday", "ruleType": "pct_gte", "params": {"threshold": 2.0}, "triggerMode": "edge", "hysteresisPct": 0.2},
                {"id": "w_rsi_hi", "enabled": True, "symbol": "*", "category": "extreme", "ruleType": "rsi_gte", "params": {"period": 14, "threshold": 70.0}, "triggerMode": "edge", "hysteresisPct": 1.0},
                {"id": "s_price", "enabled": True, "symbol": "US:STK01", "category": "price", "ruleType": "price_gte", "params": {"threshold": 1.0}, "triggerMode": "edge"},
            ],
        }
        settings = {"bollProfile": "population", "baseCurrency": "CNY", "factorWeights": an.DEFAULT_FACTOR_WEIGHTS}
        return board, portfolio, alerts, settings

    def test_enrich_full_and_enrich_quotes_fast_under_30ms(self) -> None:
        board, portfolio, alerts, settings = self._build_50_symbol_board()
        orig_row0_ind = board["rows"][0].get("indicators")
        alert_state_in: dict = {}

        # 1. Run enrich_full
        full_board, full_alert_res = an.enrich_full(board, portfolio, alerts, alert_state_in, settings)
        self.assertEqual(len(full_board["rows"]), 50)
        self.assertIsNone(orig_row0_ind)
        self.assertNotIn("indicators", board["rows"][0])  # Input board NOT mutated
        self.assertEqual(alert_state_in, {})              # Input alert_state NOT mutated
        self.assertFalse(full_alert_res["needsFullRefresh"])
        self.assertIsNone(full_alert_res["fullRefreshReason"])

        # Check all 50 rows enriched & JSON-safe (no NaN/Inf)
        for r in full_board["rows"]:
            self.assertIsNotNone(r["indicators"])
            self.assertIsInstance(r["indicators"]["techSummary"]["isChoppy"], bool)
            self.assertIsNotNone(r["chartSeedState"])
            self.assertIsNotNone(r["fundamentalMetrics"])
            self.assertIsNotNone(r["factorScore"])
        self.assertEqual(len(full_board["dca"]["snapshots"]), 3)
        self.assertIsNotNone(full_board["portfolio"])
        self.assertIsNotNone(full_board["corrMatrix"])
        self.assertEqual(len(full_board["corrMatrix"]["symbols"]), 50)
        self.assertIn("validation", full_board["factors"])
        self.assertEqual(full_board["factors"]["validation"]["excludedCategories"], ["value", "quality", "growth"])
        json.dumps(full_board["rows"], allow_nan=False)
        json.dumps(full_board["portfolio"], allow_nan=False)
        json.dumps(full_board["factors"], allow_nan=False)
        json.dumps(full_board["corrMatrix"], allow_nan=False)
        json.dumps(full_alert_res, allow_nan=False)

        # 2. Build 50-symbol quotes_bundle and benchmark enrich_quotes_fast (< 30ms!)
        quotes_bundle = {
            "schemaVersion": "2.0",
            "meta": {
                "generatedAtUtc": "2026-12-31T08:01:00Z",
                "sessions": full_board["meta"]["sessions"],
            },
            "quotes": {
                r["symbol"]: {
                    "price": round(r["quote"]["price"] * 1.015, 4),
                    "prevClose": r["quote"]["prevClose"],
                    "high": round(max(r["quote"]["high"], r["quote"]["price"] * 1.015), 4),
                    "low": r["quote"]["low"],
                    "pct": round((r["quote"]["price"] * 1.015 / r["quote"]["prevClose"] - 1.0) * 100.0, 2),
                    "volume": round(r["quote"]["volume"] * 1.1, 2),
                    "turnover": r["quote"]["turnover"],
                }
                for r in full_board["rows"]
            },
        }
        prev_price_0 = full_board["rows"][0]["quote"]["price"]
        st = full_alert_res["nextAlertState"]

        # Warm-up + 10 timed runs
        fast_board, fast_alert_res = an.enrich_quotes_fast(quotes_bundle, full_board, portfolio, alerts, st, settings)
        timings_ms: list[float] = []
        for _ in range(10):
            t0 = time.perf_counter()
            fast_board, fast_alert_res = an.enrich_quotes_fast(quotes_bundle, full_board, portfolio, alerts, st, settings)
            timings_ms.append((time.perf_counter() - t0) * 1000.0)

        median_ms = sorted(timings_ms)[len(timings_ms) // 2]
        self.assertLess(median_ms, 30.0, f"enrich_quotes_fast 50-symbol median {median_ms:.2f}ms >= 30ms red line!")

        # Verify immutability of prev_board and live update accuracy
        self.assertEqual(full_board["rows"][0]["quote"]["price"], prev_price_0)
        self.assertAlmostEqual(fast_board["rows"][0]["quote"]["price"], round(prev_price_0 * 1.015, 4), places=4)
        self.assertAlmostEqual(fast_board["rows"][0]["indicators"]["live"]["price"], round(prev_price_0 * 1.015, 4), places=4)
        self.assertFalse(fast_alert_res["needsFullRefresh"])
        json.dumps(fast_board["portfolio"], allow_nan=False)
        json.dumps(fast_alert_res, allow_nan=False)


class TestV21ChoppyFilter(unittest.TestCase):
    """v2.1 CHOPPY market filter: ADX14 < 20 and 20-bar OLS R^2 < 0.30."""

    def test_choppy_sideways_triggers_damping_and_note(self) -> None:
        # Construct 80 sideways oscillating bars with low ADX (<20) and low R^2 (<0.30)
        bars: list[dict] = []
        cur = date(2026, 1, 2)
        i = 0
        while len(bars) < 80:
            if cur.weekday() < 5:
                c = round(100.0 + 1.2 * math.sin(i * 1.15), 4)
                o = round(100.0 - 0.5 * math.sin(i * 1.15), 4)
                h = round(max(o, c) + 0.8, 4)
                lo = round(min(o, c) - 0.8, 4)
                bars.append({
                    "date": cur.isoformat(),
                    "open": o, "high": h, "low": lo, "close": c,
                    "volume": 1_000_000.0, "amount": 1_000_000.0 * c,
                })
                i += 1
            cur += timedelta(days=1)

        ind = an.calc_indicators(bars)
        ts = ind["techSummary"]
        self.assertIsNotNone(ind["dmi"]["adx14"])
        self.assertLess(ind["dmi"]["adx14"], 20.0)
        self.assertIsNotNone(ind["r2_20"])
        self.assertLess(ind["r2_20"], 0.30)
        self.assertTrue(ts["isChoppy"])
        self.assertEqual(ts["r2_20"], ind["r2_20"])
        self.assertEqual(ts["choppyDamping"], 0.5)
        self.assertEqual(ts["regime"], "CHOPPY")
        self.assertIn("震荡市", ts["choppyNote"])
        self.assertEqual(ts["trendRegime"], ind["dmi"]["trendStrength"])

        # Direct damping verification: compare identical indicator dict with r2_20=0.10 (choppy) vs 0.80 (not choppy)
        base_ind = {
            "maAlignment": "BULL",
            "bias20": 3.0,
            "macd": {"signal": "BULL", "zeroAxis": "ABOVE"},
            "dmi": {"plusDi": 18.0, "minusDi": 15.0, "adx14": 14.0, "trendStrength": "WEAK"},
            "r2_20": 0.10,
            "rsi14": 55.0, "kdj": {"j": 55.0, "signal": "NEUTRAL"}, "ret20d": 1.0,
            "divergence": {"bullish": False, "bearish": False},
            "obvTrend": "FLAT", "cmf20": 0.0, "vwapBiasPct": 0.0, "mfi14": 50.0,
            "boll": {"pctB": 0.5}, "mtfResonance": "NEUTRAL", "pos52wPct": 50.0,
        }
        ts_choppy = an._build_tech_summary(base_ind)
        non_choppy_ind = dict(base_ind, r2_20=0.80)
        ts_normal = an._build_tech_summary(non_choppy_ind)
        self.assertTrue(ts_choppy["isChoppy"])
        self.assertFalse(ts_normal["isChoppy"])
        self.assertAlmostEqual(
            ts_choppy["dimensions"]["trend"]["signed"],
            ts_normal["dimensions"]["trend"]["signed"] * 0.5,
            delta=0.2,
        )

    def test_zero_variance_flat_prices_r2_is_zero_not_nan(self) -> None:
        bars: list[dict] = []
        cur = date(2026, 1, 2)
        while len(bars) < 60:
            if cur.weekday() < 5:
                bars.append({
                    "date": cur.isoformat(),
                    "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
                    "volume": 500_000.0, "amount": 50_000_000.0,
                })
            cur += timedelta(days=1)
        ind = an.calc_indicators(bars)
        self.assertEqual(ind["r2_20"], 0.0)
        self.assertEqual(ind["techSummary"]["r2_20"], 0.0)
        self.assertTrue(ind["techSummary"]["isChoppy"])
        self.assertEqual(ind["techSummary"]["choppyDamping"], 0.5)
        json.dumps(ind, allow_nan=False)

    def test_strong_linear_uptrend_is_not_choppy_and_short_bars_safe(self) -> None:
        bars: list[dict] = []
        cur = date(2026, 1, 2)
        i = 0
        while len(bars) < 80:
            if cur.weekday() < 5:
                c = round(100.0 + 1.5 * i, 4)
                bars.append({
                    "date": cur.isoformat(),
                    "open": round(c - 0.5, 4), "high": round(c + 0.6, 4),
                    "low": round(c - 0.7, 4), "close": c,
                    "volume": 2_000_000.0, "amount": 2_000_000.0 * c,
                })
                i += 1
            cur += timedelta(days=1)
        ind = an.calc_indicators(bars)
        ts = ind["techSummary"]
        self.assertGreater(ind["r2_20"], 0.99)
        self.assertGreaterEqual(ind["dmi"]["adx14"], 20.0)
        self.assertFalse(ts["isChoppy"])
        self.assertEqual(ts["choppyDamping"], 1.0)
        self.assertIsNone(ts["choppyNote"])
        self.assertEqual(ts["regime"], "TRENDING")

        # Empty & short (<20) bars still have boolean isChoppy=False
        for short_b in ([], bars[:10]):
            s_ind = an.calc_indicators(short_b)
            self.assertIs(s_ind["techSummary"]["isChoppy"], False)
            self.assertIsNone(s_ind["r2_20"])
            self.assertEqual(s_ind["techSummary"]["choppyDamping"], 1.0)


class TestV21DualTrackCorrMatrix(unittest.TestCase):
    """v2.1 cross-market dual-track correlation matrix (weekly26 + daily60) & highCorrPairs."""

    def test_weekly26_daily60_index_exclusion_and_high_corr_pairs(self) -> None:
        # Build 180 trading days (~36 weeks) with shared weekly shock so CN and US strongly co-move
        # even when US skips some Fridays (ISO Monday weekly alignment handles holiday shifts cleanly!)
        base_dates: list[date] = []
        cur = date(2026, 1, 5)  # Monday
        while len(base_dates) < 180:
            if cur.weekday() < 5:
                base_dates.append(cur)
            cur += timedelta(days=1)

        shocks = [0.015 * math.sin(i * 0.37) + 0.01 * math.cos(i * 0.13) for i in range(len(base_dates))]

        def _build_series(ret_fn, skip_every_nth_friday: int = 0) -> list[dict]:
            out: list[dict] = []
            p = 100.0
            fri_cnt = 0
            for i, d in enumerate(base_dates):
                r = ret_fn(i)
                p = max(5.0, p * (1.0 + r))
                if skip_every_nth_friday > 0 and d.weekday() == 4:
                    fri_cnt += 1
                    if fri_cnt % skip_every_nth_friday == 0:
                        continue
                out.append({
                    "date": d.isoformat(),
                    "open": round(p, 4), "high": round(p * 1.01, 4),
                    "low": round(p * 0.99, 4), "close": round(p, 4),
                    "volume": 1_000_000.0,
                })
            return out

        klines = {
            "SH:600519": _build_series(lambda i: shocks[i]),
            "US:AAPL": _build_series(lambda i: shocks[i] * 1.05 + 0.001 * math.sin(i * 1.7), skip_every_nth_friday=3),
            "HK:00700": _build_series(lambda i: -shocks[i] * 0.95 + 0.001 * math.cos(i * 1.3)),
            "SH:600999": _build_series(lambda i: shocks[i])[-15:],  # only 15 days (~3 weeks) -> None in both!
            "IDX:SH000300": _build_series(lambda i: shocks[i]),
        }
        rows = [
            {"symbol": "SH:600519", "name": "贵州茅台", "market": "CN", "assetType": "EQUITY"},
            {"symbol": "US:AAPL", "name": "苹果", "market": "US", "assetType": "EQUITY"},
            {"symbol": "HK:00700", "name": "腾讯控股", "market": "HK", "assetType": "EQUITY"},
            {"symbol": "SH:600999", "name": "新股", "market": "CN", "assetType": "EQUITY"},
            {"symbol": "IDX:SH000300", "name": "沪深300", "market": "CN", "assetType": "INDEX"},
        ]

        cm = an.calc_corr_matrix(rows, klines)
        self.assertEqual(cm["symbols"], ["SH:600519", "US:AAPL", "HK:00700", "SH:600999"])
        self.assertNotIn("IDX:SH000300", cm["symbols"])
        self.assertEqual(cm["names"]["US:AAPL"], "苹果")
        self.assertEqual(cm["markets"]["HK:00700"], "HK")
        self.assertIn("weekly26", cm["tzLagNote"])
        self.assertIn("16小时", cm["tzLagNote"])

        w = cm["weekly26"]
        d = cm["daily60"]
        self.assertEqual(len(w), 4)
        self.assertEqual(len(d), 4)

        # Diagonal check
        self.assertEqual(w[0][0], 1.0)
        self.assertEqual(w[1][1], 1.0)
        self.assertEqual(w[2][2], 1.0)
        self.assertIsNone(w[3][3])  # < 10 weekly returns
        self.assertIsNone(d[3][3])  # < 20 daily returns

        # Symmetry & strong positive (CN-US) / negative (CN-HK) correlation
        self.assertEqual(w[0][1], w[1][0])
        self.assertGreater(w[0][1], 0.90)
        self.assertLess(w[0][2], -0.90)
        self.assertIsNone(w[0][3])
        self.assertIsNone(d[0][3])

        # highCorrPairs detects both positive and negative |corr| >= 0.75 on weekly26
        pair_set = {(p["a"], p["b"], p["basis"]) for p in cm["highCorrPairs"]}
        self.assertIn(("SH:600519", "US:AAPL", "weekly26"), pair_set)
        self.assertIn(("SH:600519", "HK:00700", "weekly26"), pair_set)
        self.assertIn(("US:AAPL", "HK:00700", "weekly26"), pair_set)
        self.assertTrue(all(abs(p["corr"]) >= 0.75 for p in cm["highCorrPairs"]))
        json.dumps(cm, allow_nan=False)


class TestV21FactorRankICValidation(unittest.TestCase):
    """v2.1 Honest PIT pure price/volume non-overlapping 20d Spearman RankIC / ICIR validation."""

    def _make_drift_pool(self, n_stocks: int, n_bars: int) -> tuple[list[dict], dict[str, list[dict]]]:
        rows: list[dict] = []
        klines: dict[str, list[dict]] = {}
        mkts = ("CN", "HK", "US")
        trading_dates: list[str] = []
        cur = date(2025, 1, 2)
        while len(trading_dates) < n_bars:
            if cur.weekday() < 5:
                trading_dates.append(cur.isoformat())
            cur += timedelta(days=1)

        for k in range(n_stocks):
            mkt = mkts[k % 3]
            sym = f"{'SH' if mkt == 'CN' else mkt}:S{k:03d}"
            # Persistent cross-sectional drift + tiny high-freq jitter (no 90d cosine cycle)
            drift = -0.0025 + k * 0.00035
            bars: list[dict] = []
            p = 50.0 + k * 2.0
            for i, ds in enumerate(trading_dates):
                if i > 0:
                    ret = drift + 0.0006 * math.sin(i * 1.3 + k * 0.7)
                    p = max(2.0, round(p * (1.0 + ret), 4))
                bars.append({
                    "date": ds, "open": p, "high": round(p * 1.005, 4),
                    "low": round(p * 0.995, 4), "close": p, "volume": 1_000_000.0,
                })
            klines[sym] = bars
            rows.append({"symbol": sym, "name": sym, "market": mkt, "assetType": "EQUITY"})
        # Add an INDEX row that must be excluded from tradable pool
        klines["IDX:USSPX"] = _make_bars(count=n_bars, start_date=date(2025, 1, 2), base_price=5000.0)
        rows.append({"symbol": "IDX:USSPX", "name": "SPX", "market": "US", "assetType": "INDEX"})
        return rows, klines

    def test_pit_exclusions_non_overlapping_rank_ic_and_significance_gates(self) -> None:
        # 1. Sufficient sample (N=18 >= 15) and sufficient history (300 bars -> >= 6 periods)
        rows18, kl18 = self._make_drift_pool(18, 300)
        val = an.calc_factor_validation(rows18, kl18)

        self.assertEqual(val["excludedCategories"], ["value", "quality", "growth"])
        self.assertIn("无前视偏差", val["excludedReason"])
        self.assertEqual(set(val["categories"].keys()), {"momentum", "lowVol", "priceVol"})
        self.assertGreaterEqual(val["periodsCount"], 6)
        self.assertTrue(val["isStatisticallySignificant"])

        mom = val["categories"]["momentum"]
        self.assertGreaterEqual(mom["periodsCount"], 6)
        self.assertAlmostEqual(mom["avgSampleSize"], 18.0, places=1)
        self.assertTrue(mom["isStatisticallySignificant"])
        self.assertGreater(mom["meanRankIC"], 0.6)
        self.assertGreater(mom["winRate"], 0.8)

        # Verify strictly non-overlapping period boundaries
        p_ics = mom["periodICs"]
        for i in range(len(p_ics) - 1):
            self.assertLessEqual(p_ics[i]["endDate"], p_ics[i + 1]["startDate"])
        json.dumps(val, allow_nan=False)

        # 2. Small sample (N=6 < 15): honestly mark isStatisticallySignificant=False while preserving reference values
        rows6, kl6 = self._make_drift_pool(6, 300)
        val_small = an.calc_factor_validation(rows6, kl6)
        self.assertFalse(val_small["isStatisticallySignificant"])
        mom_s = val_small["categories"]["momentum"]
        self.assertFalse(mom_s["isStatisticallySignificant"])
        self.assertAlmostEqual(mom_s["avgSampleSize"], 6.0, places=1)
        self.assertIsNotNone(mom_s["meanRankIC"])
        self.assertIsNotNone(mom_s["winRate"])
        self.assertGreaterEqual(mom_s["periodsCount"], 6)

        # 3. Short history (120 bars -> momentum has < 6 periods): isStatisticallySignificant=False
        rows18_short, kl18_short = self._make_drift_pool(18, 120)
        val_short = an.calc_factor_validation(rows18_short, kl18_short)
        self.assertLess(val_short["categories"]["momentum"]["periodsCount"], 6)
        self.assertFalse(val_short["categories"]["momentum"]["isStatisticallySignificant"])
        json.dumps(val_small, allow_nan=False)
        json.dumps(val_short, allow_nan=False)


class TestV21PeriodTypeIsolation(unittest.TestCase):
    """v2.1 heterogeneous financial report periodType marker & market-level comparison warning."""

    def test_heterogeneous_period_type_warning_within_market_and_fast_preservation(self) -> None:
        bars_a = _make_bars(80, base_price=100.0)
        bars_b = _make_bars(80, base_price=200.0)
        bars_c = _make_bars(80, base_price=50.0)
        bars_d = _make_bars(80, base_price=60.0)
        bars_e = _make_bars(80, base_price=20.0)

        board = {
            "schemaVersion": "2.0",
            "meta": {"generatedAtUtc": "2026-12-31T08:00:00Z", "sessions": {}},
            "fxRates": _sample_fx_rates(),
            "benchmarks": {},
            "klines": {
                "HK:00700": bars_a,
                "HK:09988": bars_b,
                "HK:02800": bars_e,
                "SH:600519": bars_c,
                "SH:600036": bars_d,
            },
            "rows": [
                {
                    "symbol": "HK:00700", "name": "腾讯控股", "market": "HK", "assetType": "EQUITY",
                    "sectorType": "NON_FINANCIAL", "currency": "HKD",
                    "quote": {"price": 400.0, "prevClose": 395.0, "currency": "HKD", "totalCap": 3800e9},
                    "fundamentals": {
                        "reportCurrency": "CNY",
                        "history": [
                            {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 650e9, "netIncome": 180e9, "totalEquity": 900e9, "totalAssets": 1600e9},
                            {"reportDate": "2026-06-30", "periodType": "H1", "isCumulative": True, "revenue": 350e9, "netIncome": 100e9, "totalEquity": 950e9, "totalAssets": 1650e9},
                        ],
                    },
                },
                {
                    "symbol": "HK:09988", "name": "阿里巴巴-W", "market": "HK", "assetType": "EQUITY",
                    "sectorType": "NON_FINANCIAL", "currency": "HKD",
                    "quote": {"price": 100.0, "prevClose": 98.0, "currency": "HKD", "totalCap": 1900e9},
                    "fundamentals": {
                        "reportCurrency": "CNY",
                        "history": [
                            {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 900e9, "netIncome": 120e9, "totalEquity": 1000e9, "totalAssets": 1700e9},
                            {"reportDate": "2026-09-30", "periodType": "Q3", "isCumulative": True, "revenue": 700e9, "netIncome": 95e9, "totalEquity": 1020e9, "totalAssets": 1750e9},
                        ],
                    },
                },
                {
                    "symbol": "HK:02800", "name": "盈富基金", "market": "HK", "assetType": "ETF",
                    "sectorType": "NON_FINANCIAL", "currency": "HKD",
                    "quote": {"price": 20.0, "prevClose": 19.8, "currency": "HKD"},
                },
                {
                    "symbol": "SH:600519", "name": "贵州茅台", "market": "CN", "assetType": "EQUITY",
                    "sectorType": "NON_FINANCIAL", "currency": "CNY",
                    "quote": {"price": 1500.0, "prevClose": 1490.0, "currency": "CNY", "totalCap": 1900e9},
                    "fundamentals": {
                        "reportCurrency": "CNY",
                        "history": [
                            {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 170e9, "netIncome": 86e9, "totalEquity": 230e9, "totalAssets": 280e9},
                        ],
                    },
                },
                {
                    "symbol": "SH:600036", "name": "招商银行", "market": "CN", "assetType": "EQUITY",
                    "sectorType": "BANK", "currency": "CNY",
                    "quote": {"price": 40.0, "prevClose": 39.5, "currency": "CNY", "totalCap": 1000e9},
                    "fundamentals": {
                        "reportCurrency": "CNY",
                        "history": [
                            {"reportDate": "2025-12-31", "periodType": "FY", "isCumulative": True, "revenue": 330e9, "netIncome": 145e9, "totalEquity": 1050e9, "totalAssets": 11500e9},
                        ],
                    },
                },
            ],
        }

        full_board, _ = an.enrich_full(board, None, None, {}, {})
        by_sym = {r["symbol"]: r for r in full_board["rows"]}

        # HK has mixed H1 and Q3 -> warning populated on corporate stocks, not on exempt ETF
        fm_700 = by_sym["HK:00700"]["fundamentalMetrics"]
        fm_9988 = by_sym["HK:09988"]["fundamentalMetrics"]
        fm_2800 = by_sym["HK:02800"]["fundamentalMetrics"]
        self.assertEqual(fm_700["periodType"], "H1")
        self.assertEqual(fm_9988["periodType"], "Q3")
        self.assertIsNotNone(fm_700["periodComparisonWarning"])
        self.assertIn("H1/Q3", fm_700["periodComparisonWarning"])
        self.assertIsNotNone(fm_9988["periodComparisonWarning"])
        self.assertIn("H1/Q3", fm_9988["periodComparisonWarning"])
        self.assertIsNone(fm_2800["periodComparisonWarning"])

        # CN has homogeneous FY -> no warning!
        fm_519 = by_sym["SH:600519"]["fundamentalMetrics"]
        fm_036 = by_sym["SH:600036"]["fundamentalMetrics"]
        self.assertEqual(fm_519["periodType"], "FY")
        self.assertEqual(fm_036["periodType"], "FY")
        self.assertIsNone(fm_519["periodComparisonWarning"])
        self.assertIsNone(fm_036["periodComparisonWarning"])

        # Verify enrich_quotes_fast preserves periodType, periodComparisonWarning, corrMatrix, validation
        q_bundle = {
            "meta": {"generatedAtUtc": "2026-12-31T08:05:00Z"},
            "quotes": {"HK:00700": {"price": 405.0, "prevClose": 395.0, "pct": 2.53}},
        }
        fast_board, _ = an.enrich_quotes_fast(q_bundle, full_board, None, None, {}, {})
        fast_700 = next(r for r in fast_board["rows"] if r["symbol"] == "HK:00700")["fundamentalMetrics"]
        self.assertEqual(fast_700["periodType"], "H1")
        self.assertEqual(fast_700["periodComparisonWarning"], fm_700["periodComparisonWarning"])
        self.assertIn("corrMatrix", fast_board)
        self.assertIn("validation", fast_board["factors"])
        json.dumps(full_board["rows"], allow_nan=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
