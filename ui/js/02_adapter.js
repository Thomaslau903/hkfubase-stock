/* 02_adapter.js - Defensive Data Normalization Layer for v2 / v2.1 Contract Board */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;

  var DEFAULT_BENCHMARK_ORDER = [
    "IDX:SH000300",
    "IDX:HKHSI",
    "IDX:HKHSTECH",
    "IDX:USSPX",
    "IDX:USNDX"
  ];

  var BENCHMARK_FALLBACK_NAMES = {
    "IDX:SH000300": { name: "沪深300", market: "CN" },
    "IDX:HKHSI": { name: "恒生指数", market: "HK" },
    "IDX:HKHSTECH": { name: "恒生科技", market: "HK" },
    "IDX:USSPX": { name: "标普500", market: "US" },
    "IDX:USNDX": { name: "纳指100", market: "US" }
  };

  function getRows(board) {
    if (!board || !Array.isArray(board.rows)) return [];
    return board.rows;
  }

  function getRowBySymbol(board, symbol) {
    var rows = getRows(board);
    for (var i = 0; i < rows.length; i++) {
      if (rows[i] && rows[i].symbol === symbol) return rows[i];
    }
    return null;
  }

  function getBenchmarksList(board) {
    var bm = (board && board.benchmarks) || {};
    var seen = {};
    var out = [];
    for (var i = 0; i < DEFAULT_BENCHMARK_ORDER.length; i++) {
      var sym = DEFAULT_BENCHMARK_ORDER[i];
      if (bm[sym]) {
        out.push(bm[sym]);
        seen[sym] = true;
      } else {
        var fb = BENCHMARK_FALLBACK_NAMES[sym];
        out.push({
          symbol: sym,
          name: fb ? fb.name : sym,
          market: fb ? fb.market : "US",
          quote: { price: null, pct: null, change: null },
          status: "missing"
        });
        seen[sym] = true;
      }
    }
    var keys = Object.keys(bm);
    for (var j = 0; j < keys.length; j++) {
      if (!seen[keys[j]] && bm[keys[j]]) out.push(bm[keys[j]]);
    }
    return out;
  }

  function getDegradationFlags(row) {
    if (!row) {
      return { unadjusted: false, isStale: false, ccyMismatch: false, any: false };
    }
    var km = row.klineMeta || {};
    var q = row.quote || {};
    var fund = row.fundamentals || {};
    var fm = row.fundamentalMetrics || {};
    var unadjusted = km.adjustMethod === "unadjusted";
    var isStale = Boolean(q.isStale === true || km.isStale === true);
    var ccyMismatch = Boolean(
      fund.currencyMismatchWithQuote === true ||
      fm.currencyMismatchWithQuote === true ||
      (fund.reportCurrency && (q.currency || row.currency) && fund.reportCurrency !== (q.currency || row.currency))
    );
    return {
      unadjusted: unadjusted,
      isStale: isStale,
      ccyMismatch: ccyMismatch,
      reportCurrency: fund.reportCurrency || fm.reportCurrency || null,
      quoteCurrency: q.currency || row.currency || null,
      any: unadjusted || isStale || ccyMismatch
    };
  }

  function getGlobalDegradationSummary(board) {
    var rows = getRows(board);
    var unadjustedSyms = [];
    var staleSyms = [];
    var ccyMismatchSyms = [];
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (!r) continue;
      var flags = getDegradationFlags(r);
      if (flags.unadjusted) unadjustedSyms.push(r.symbol);
      if (flags.isStale) staleSyms.push(r.symbol);
      if (flags.ccyMismatch) ccyMismatchSyms.push(r.symbol);
    }
    var fxStale = Boolean(board && board.fxRates && board.fxRates.isStale === true);
    return {
      unadjustedSyms: unadjustedSyms,
      staleSyms: staleSyms,
      ccyMismatchSyms: ccyMismatchSyms,
      fxStale: fxStale
    };
  }

  var RATING_ZH = {
    STRONG_BUY: "强势多头",
    BUY: "偏强多头",
    HOLD: "震荡中性",
    NEUTRAL: "震荡中性",
    SELL: "偏弱谨慎",
    STRONG_SELL: "弱势空头"
  };

  function getTechSummary(row) {
    var ind = (row && row.indicators) || {};
    var ts = ind.techSummary || ind.summary || {};
    var regime = ind.regime || ind.trendQuality || {};
    var rawLbl = ts.label || ts.bias || ts.signal || (ts.rating && RATING_ZH[ts.rating]) || ts.rating || "中性";
    var r2Raw = ts.r2 !== undefined ? ts.r2
      : (ts.rSquared !== undefined ? ts.rSquared
      : (ts.trendR2 !== undefined ? ts.trendR2
      : (ts.linregR2 !== undefined ? ts.linregR2
      : (regime.r2 !== undefined ? regime.r2 : regime.rSquared))));
    var isChoppy = Boolean(ts.isChoppy === true || regime.isChoppy === true);
    return {
      score: U.toNum(ts.score !== undefined ? ts.score : ts.totalScore),
      label: rawLbl,
      rating: ts.rating || null,
      isChoppy: isChoppy,
      r2: U.toNum(r2Raw),
      regimeLabel: ts.regimeLabel || regime.label || null,
      dimensions: ts.dimensions || null,
      signals: Array.isArray(ts.signals) ? ts.signals : [],
      trend: ts.trend || ts.trendSignal || null,
      momentum: ts.momentum || ts.momentumSignal || null,
      volatility: ts.volatility || ts.volSignal || null,
      volumePrice: ts.volumePrice || ts.priceVolSignal || null,
      weeklyResonance: ts.weeklyResonance || ind.mtfResonance || ind.weeklyResonance || null
    };
  }

  var NAV_STATUS_ZH = {
    REALTIME: "实时估算",
    REALTIME_IOPV: "实时估算",
    LIVE_IOPV: "实时估算",
    IOPV_LIVE: "实时估算",
    ESTIMATED: "实时估算",
    EST: "实时估算",
    T1_NAV: "T-1净值",
    "T-1": "T-1净值",
    "T-1_NAV": "T-1净值",
    PREV_NAV: "T-1净值",
    OFFICIAL_NAV: "T-1净值",
    UNAVAILABLE: "暂无净值",
    MISSING: "暂无净值"
  };

  function formatNavStatusLabel(raw) {
    if (!raw) return null;
    var s = String(raw).trim();
    if (!s) return null;
    var up = s.toUpperCase();
    if (NAV_STATUS_ZH[up]) return NAV_STATUS_ZH[up];
    return s;
  }

  function getEtfMeta(row) {
    if (!row || (row.assetType !== "ETF" && !row.etfMeta)) return null;
    var em = row.etfMeta;
    if (!em || typeof em !== "object") return null;
    var iopv = U.toNum(em.iopv !== undefined ? em.iopv : em.nav);
    var prem = U.toNum(em.premiumDiscountPct !== undefined ? em.premiumDiscountPct : em.premiumPct);
    var navStatusRaw = em.navStatus || em.iopvStatus || em.navType || null;
    var navStatusLabel = formatNavStatusLabel(navStatusRaw);
    if (!navStatusLabel && iopv !== null) {
      navStatusLabel = em.iopv !== undefined && em.iopv !== null ? "实时估算" : "T-1净值";
    }
    return {
      aum: U.toNum(em.aum),
      trackingIndex: em.trackingIndex || null,
      iopv: iopv,
      premiumDiscountPct: prem,
      navStatus: navStatusRaw,
      navStatusLabel: navStatusLabel,
      navDate: em.navDate || null,
      expenseRatio: U.toNum(em.expenseRatio),
      dividendYieldTtm: U.toNum(em.dividendYieldTtm)
    };
  }

  function getPeriodInfo(row) {
    var fm = (row && row.fundamentalMetrics) || {};
    var latest = (row && row.fundamentals && row.fundamentals.latest) || {};
    var pt = fm.periodType || latest.periodType || null;
    var rDate = fm.reportDate || latest.reportDate || latest.date || null;
    var isCum = typeof latest.isCumulative === "boolean" ? latest.isCumulative : null;
    return {
      periodType: pt ? String(pt).toUpperCase() : null,
      reportDate: rDate ? String(rDate) : null,
      isCumulative: isCum
    };
  }

  function getCoreIndicatorVal(row, key) {
    var ind = (row && row.indicators) || {};
    if (ind[key] !== undefined && ind[key] !== null) return ind[key];
    if (ind.daily && ind.daily[key] !== undefined) return ind.daily[key];
    if (ind.core && ind.core[key] !== undefined) return ind.core[key];
    if (ind.live && ind.live[key] !== undefined) return ind.live[key];
    return null;
  }

  function getFundamentalMetric(row, key) {
    var fm = (row && row.fundamentalMetrics) || {};
    if (fm[key] !== undefined && fm[key] !== null) return fm[key];
    if (fm.metrics && fm.metrics[key] !== undefined) return fm.metrics[key];
    if (fm.valuation && fm.valuation[key] !== undefined) return fm.valuation[key];
    if (fm.profitability && fm.profitability[key] !== undefined) return fm.profitability[key];
    if (fm.growth && fm.growth[key] !== undefined) return fm.growth[key];
    if (fm.solvency && fm.solvency[key] !== undefined) return fm.solvency[key];
    var latest = (row && row.fundamentals && row.fundamentals.latest) || {};
    if (latest[key] !== undefined && latest[key] !== null) return latest[key];
    return null;
  }

  function getFactorClusters(row) {
    var fs = (row && row.factorScore) || null;
    if (!fs) return null;
    var keys = ["value", "quality", "growth", "momentum", "lowVol", "priceVol"];
    var out = {};
    var src = fs.clusters || fs.scores || fs.zScores || fs.factors || fs;
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      var v = src[k];
      if (v && typeof v === "object") {
        var n = U.toNum(v.zScore !== undefined ? v.zScore : (v.score !== undefined ? v.score : v.value));
        out[k] = n;
      } else {
        out[k] = U.toNum(v);
      }
    }
    return out;
  }

  function getCorrMatrix(board) {
    if (!board || typeof board !== "object") return null;
    var candidates = [
      board.corrMatrix,
      board.correlationMatrix,
      board.factors && board.factors.corrMatrix,
      board.factors && board.factors.correlationMatrix,
      board.factors && board.factors.correlation,
      board.portfolio && board.portfolio.corrMatrix
    ];
    for (var i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      if (c && typeof c === "object" && (c.weekly26 || c.daily60 || Array.isArray(c.matrix) || Array.isArray(c.symbols))) {
        return c;
      }
    }
    return null;
  }

  function getRankIc(board) {
    if (!board || typeof board !== "object") return null;
    var candidates = [
      board.factors && board.factors.rankIc,
      board.factors && board.factors.icAnalysis,
      board.factors && board.factors.factorValidation,
      board.factors && board.factors.icStats,
      board.factors && board.factors.priceVolIc,
      board.factors && board.factors.validation,
      board.rankIc,
      board.factorValidation
    ];
    for (var i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      if (c && typeof c === "object") return c;
    }
    return null;
  }

  function getKlineBars(board, symbol) {
    if (!board || !board.klines || !board.klines[symbol]) return [];
    var raw = board.klines[symbol];
    if (!Array.isArray(raw)) return [];
    return raw;
  }

  function getDcaSeries(board, symbol) {
    if (!board) return [];
    if (board.dca && board.dca.series && Array.isArray(board.dca.series[symbol]) && board.dca.series[symbol].length > 0) {
      return board.dca.series[symbol];
    }
    var kl = getKlineBars(board, symbol);
    var out = [];
    for (var i = 0; i < kl.length; i++) {
      var b = kl[i];
      if (b && b.date && U.isNum(b.close)) out.push({ date: b.date, close: b.close });
    }
    return out;
  }

  function getAllAnnouncements(board) {
    var rows = getRows(board);
    var all = [];
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var ann = r && r.announcements;
      if (!ann || !Array.isArray(ann.items)) continue;
      for (var j = 0; j < ann.items.length; j++) {
        var it = ann.items[j];
        if (!it) continue;
        all.push({
          id: it.id || (r.symbol + "_" + j),
          symbol: r.symbol,
          name: r.name,
          market: r.market,
          source: ann.source || "",
          title: it.title || "",
          titleZh: it.titleZh || it.title || "",
          category: it.category || "OTHER",
          formType: it.formType || "",
          date: it.date || "",
          url: it.url || "",
          docFormat: it.docFormat || "",
          lang: it.lang || "ZH"
        });
      }
    }
    all.sort(function (a, b) {
      return String(b.date || "").localeCompare(String(a.date || ""));
    });
    return all;
  }

  function getFxPairs(fxRates) {
    if (!fxRates || !fxRates.matrix) return [];
    var m = fxRates.matrix;
    var pm = fxRates.prevMatrix || {};
    var pairs = [
      { label: "USD/CNY", from: "USD", to: "CNY" },
      { label: "USD/HKD", from: "USD", to: "HKD" },
      { label: "HKD/CNY", from: "HKD", to: "CNY" }
    ];
    var res = [];
    for (var i = 0; i < pairs.length; i++) {
      var p = pairs[i];
      var cur = m[p.from] && U.isNum(m[p.from][p.to]) ? m[p.from][p.to] : null;
      var prev = pm[p.from] && U.isNum(pm[p.from][p.to]) ? pm[p.from][p.to] : null;
      var pct = (cur !== null && prev !== null && prev > 0) ? ((cur / prev - 1) * 100) : null;
      res.push({ label: p.label, rate: cur, prevRate: prev, pct: pct });
    }
    return res;
  }

  WB.Adapter = {
    getRows: getRows,
    getRowBySymbol: getRowBySymbol,
    getBenchmarksList: getBenchmarksList,
    getDegradationFlags: getDegradationFlags,
    getGlobalDegradationSummary: getGlobalDegradationSummary,
    getTechSummary: getTechSummary,
    getEtfMeta: getEtfMeta,
    getPeriodInfo: getPeriodInfo,
    getCoreIndicatorVal: getCoreIndicatorVal,
    getFundamentalMetric: getFundamentalMetric,
    getFactorClusters: getFactorClusters,
    getCorrMatrix: getCorrMatrix,
    getRankIc: getRankIc,
    getKlineBars: getKlineBars,
    getDcaSeries: getDcaSeries,
    getAllAnnouncements: getAllAnnouncements,
    getFxPairs: getFxPairs
  };
})(typeof window !== "undefined" ? window : globalThis);
