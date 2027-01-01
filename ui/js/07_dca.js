/* 07_dca.js - Multi-Market Smart DCA & Lump-Sum Backtest Engine (100% Aligned with Agent B, Zero DOM) */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function dateToEpochDay(dateStr) {
    var parts = String(dateStr || "").trim().split("-");
    if (parts.length < 3) return null;
    var y = parseInt(parts[0], 10);
    var m = parseInt(parts[1], 10);
    var d = parseInt(parts[2], 10);
    if (!Number.isFinite(y) || !Number.isFinite(m) || !Number.isFinite(d)) return null;
    return Math.floor(Date.UTC(y, m - 1, d) / 86400000);
  }

  function getBucketKey(dateStr, epochDay, frequency) {
    if (frequency === "weekly") {
      return String(Math.floor((epochDay - 4) / 7));
    }
    if (frequency === "biweekly") {
      return String(Math.floor((epochDay - 4) / 14));
    }
    return String(dateStr).slice(0, 7);
  }

  function normalizeSeries(series) {
    if (!Array.isArray(series)) return [];
    var out = [];
    for (var i = 0; i < series.length; i++) {
      var item = series[i];
      var dateStr = null;
      var closeVal = null;
      if (Array.isArray(item) && item.length >= 2) {
        dateStr = String(item[0]);
        closeVal = Number(item[1]);
      } else if (item && typeof item === "object") {
        dateStr = String(item.date || "");
        closeVal = Number(item.close);
      }
      var ed = dateToEpochDay(dateStr);
      if (ed !== null && isFiniteNum(closeVal) && closeVal > 0) {
        out.push({ date: dateStr.slice(0, 10), epochDay: ed, close: closeVal });
      }
    }
    out.sort(function (a, b) { return a.epochDay - b.epochDay; });
    return out;
  }

  function precomputeFullSignals(full) {
    var n = full.length;
    var ma250 = new Array(n);
    var peak250 = new Array(n);
    for (var i = 0; i < n; i++) {
      if (i >= 249) {
        var sum = 0;
        for (var k = i - 249; k <= i; k++) sum += full[k].close;
        ma250[i] = sum / 250.0;
      } else {
        ma250[i] = null;
      }
      if (i >= 19) {
        var start = Math.max(0, i - 249);
        var mx = -Infinity;
        for (var j = start; j <= i; j++) {
          if (full[j].close > mx) mx = full[j].close;
        }
        peak250[i] = mx;
      } else {
        peak250[i] = null;
      }
    }
    return { ma250: ma250, peak250: peak250 };
  }

  function getMultiplier(strategy, fullIdx, full, signals) {
    var strat = strategy || "fixed_dca";
    if (strat === "regular" || strat === "fixed" || strat === "fixed_dca") return 1.0;
    if (fullIdx <= 0) return 1.0;
    var prev = fullIdx - 1;
    var prevClose = full[prev].close;

    if (strat === "ma_deviation") {
      var m = signals.ma250[prev];
      if (m === null || m <= 0) return 1.0;
      var dev = (prevClose / m - 1.0) * 100.0;
      if (dev <= -20.0) return 2.0;
      if (dev <= -10.0) return 1.5;
      if (dev <= 0.0) return 1.2;
      if (dev <= 10.0) return 1.0;
      if (dev <= 20.0) return 0.7;
      return 0.4;
    }

    if (strat === "drawdown") {
      var pk = signals.peak250[prev];
      if (pk === null || pk <= 0) return 1.0;
      var dd = (prevClose / pk - 1.0) * 100.0;
      if (dd <= -30.0) return 2.0;
      if (dd <= -20.0) return 1.6;
      if (dd <= -10.0) return 1.3;
      if (dd <= -5.0) return 1.1;
      return 1.0;
    }

    return 1.0;
  }

  function calcXirr(cashflows) {
    if (!Array.isArray(cashflows) || cashflows.length < 2) return null;
    var t0 = cashflows[0].epochDay;
    var tEnd = cashflows[cashflows.length - 1].epochDay;
    for (var i = 0; i < cashflows.length; i++) {
      if (cashflows[i].epochDay < t0) t0 = cashflows[i].epochDay;
      if (cashflows[i].epochDay > tEnd) tEnd = cashflows[i].epochDay;
    }
    var spanDays = tEnd - t0;
    if (spanDays < 30) return null;

    var hasPos = false;
    var hasNeg = false;
    for (var j = 0; j < cashflows.length; j++) {
      if (cashflows[j].amount > 0) hasPos = true;
      if (cashflows[j].amount < 0) hasNeg = true;
    }
    if (!hasPos || !hasNeg) return null;

    function npv(r) {
      var s = 0.0;
      var base = 1.0 + r;
      if (base <= 0) return NaN;
      for (var k = 0; k < cashflows.length; k++) {
        var dt = (cashflows[k].epochDay - t0) / 365.0;
        s += cashflows[k].amount / Math.pow(base, dt);
      }
      return s;
    }

    function dnpv(r) {
      var s = 0.0;
      var base = 1.0 + r;
      if (base <= 0) return NaN;
      for (var k = 0; k < cashflows.length; k++) {
        var dt = (cashflows[k].epochDay - t0) / 365.0;
        if (dt === 0) continue;
        s -= dt * cashflows[k].amount / Math.pow(base, dt + 1.0);
      }
      return s;
    }

    // Try Newton-Raphson first from reasonable guesses
    var guesses = [0.08, 0.0, 0.2, -0.2, 0.5];
    for (var g = 0; g < guesses.length; g++) {
      var r = guesses[g];
      var ok = true;
      for (var iter = 0; iter < 60; iter++) {
        var f = npv(r);
        var df = dnpv(r);
        if (!Number.isFinite(f) || !Number.isFinite(df) || Math.abs(df) < 1e-14) {
          ok = false;
          break;
        }
        var next = r - f / df;
        if (!Number.isFinite(next) || next <= -0.999999 || next > 1000.0) {
          ok = false;
          break;
        }
        if (Math.abs(next - r) < 1e-10 && Math.abs(npv(next)) < 1e-6) {
          return next * 100.0;
        }
        r = next;
      }
      if (ok && Math.abs(npv(r)) < 1e-5) return r * 100.0;
    }

    // Robust Bisection fallback
    var lo = -0.9999;
    var hi = 1.0;
    var fLo = npv(lo);
    var fHi = npv(hi);
    var expand = 0;
    while (Number.isFinite(fLo) && Number.isFinite(fHi) && fLo * fHi > 0 && hi < 1000.0 && expand < 30) {
      hi *= 2.0;
      fHi = npv(hi);
      expand++;
    }
    if (!Number.isFinite(fLo) || !Number.isFinite(fHi) || fLo * fHi > 0) return null;

    for (var bi = 0; bi < 120; bi++) {
      var mid = 0.5 * (lo + hi);
      var fMid = npv(mid);
      if (!Number.isFinite(fMid)) return null;
      if (Math.abs(fMid) < 1e-8 || Math.abs(hi - lo) < 1e-11) {
        return mid * 100.0;
      }
      if (fLo * fMid <= 0) {
        hi = mid;
        fHi = fMid;
      } else {
        lo = mid;
        fLo = fMid;
      }
    }
    return 0.5 * (lo + hi) * 100.0;
  }

  function calcSharpe(dailyRets) {
    var m = dailyRets.length;
    if (m < 20) return null;
    var sum = 0;
    for (var i = 0; i < m; i++) sum += dailyRets[i];
    var mean = sum / m;
    var sq = 0;
    for (var j = 0; j < m; j++) {
      var diff = dailyRets[j] - mean;
      sq += diff * diff;
    }
    var std = Math.sqrt(sq / (m - 1));
    if (std <= 1e-12) return null;
    return (mean * 252.0 - 0.02) / (std * Math.sqrt(252.0));
  }

  function sliceLookback(full, years) {
    var n = full.length;
    if (n === 0) return [];
    var endEd = full[n - 1].epochDay;
    var useCutoff = isFiniteNum(years) && years > 0;
    var cutoff = useCutoff ? (endEd - Math.round(years * 365.25)) : -Infinity;
    var sliced = [];
    for (var i = 0; i < n; i++) {
      if (full[i].epochDay >= cutoff) {
        sliced.push({
          fullIdx: i,
          date: full[i].date,
          epochDay: full[i].epochDay,
          close: full[i].close
        });
      }
    }
    return sliced;
  }

  function finalizeMetrics(opts) {
    var invested = opts.invested;
    var finalValue = opts.finalValue;
    var totalFees = opts.totalFees;
    var shares = opts.shares;
    var endClose = opts.endClose;
    var nav = opts.nav;
    var maxDDTwrr = opts.maxDDTwrr;
    var maxDDAcct = opts.maxDDAcct;
    var dailyTwrrRets = opts.dailyTwrrRets;
    var cashflows = opts.cashflows;
    var firstBuyEd = opts.firstBuyEd;
    var endEd = opts.endEd;

    var profit = finalValue - invested;
    var returnPct = invested > 0 ? (profit / invested) * 100.0 : null;
    var xirrList = cashflows.concat([{ epochDay: endEd, amount: finalValue }]);
    var xirrPct = calcXirr(xirrList);
    var twrrPct = (nav - 1.0) * 100.0;
    var spanDays = endEd - firstBuyEd;
    var twrrAnnPct = (spanDays >= 30 && nav > 0) ? (Math.pow(nav, 365.0 / spanDays) - 1.0) * 100.0 : null;
    var sharpe = calcSharpe(dailyTwrrRets);
    var calmar = (twrrAnnPct !== null && maxDDTwrr < 0) ? (twrrAnnPct / Math.abs(maxDDTwrr)) : null;
    var avgCost = shares > 0 ? (invested / shares) : null;

    return {
      strategy: opts.strategy,
      frequency: opts.frequency,
      years: opts.years,
      feeRate: opts.feeRate,
      startDate: opts.startDate,
      endDate: opts.endDate,
      spanDays: spanDays,
      tradingDays: opts.tradingDays,
      buyCount: opts.contributions.length,
      contributionsCount: opts.contributions.length,
      invested: invested,
      totalInvested: invested,
      totalFee: totalFees,
      totalFees: totalFees,
      shares: shares,
      avgCost: avgCost,
      lastClose: endClose,
      endClose: endClose,
      finalValue: finalValue,
      value: finalValue,
      profit: profit,
      returnPct: returnPct,
      totalReturnPct: returnPct,
      xirrPct: xirrPct,
      xirr: xirrPct,
      twrrPct: twrrPct,
      twrr: twrrPct,
      twrrAnnPct: twrrAnnPct,
      maxDD_TWRR: maxDDTwrr,
      maxDD_Account: maxDDAcct,
      sharpe: sharpe,
      calmar: calmar,
      curve: opts.curve,
      contributions: opts.contributions
    };
  }

  function runDcaBacktest(series, params) {
    var p = params || {};
    var amount = isFiniteNum(p.amount) ? p.amount : (isFiniteNum(p.baseAmount) ? p.baseAmount : 1000.0);
    var frequency = p.frequency || "monthly";
    var years = p.years !== undefined ? p.years : 3;
    var strategy = p.strategy || "fixed_dca";
    var feeRate = isFiniteNum(p.feeRate) ? p.feeRate : (isFiniteNum(p.fee_rate) ? p.fee_rate : 0.0003);

    var full = normalizeSeries(series);
    if (full.length === 0 || amount <= 0) return null;

    var signals = precomputeFullSignals(full);
    var win = sliceLookback(full, years);
    if (win.length === 0) return null;

    var lastBucket = null;
    var shares = 0.0;
    var invested = 0.0;
    var totalFees = 0.0;
    var nav = 1.0;
    var peakNav = 1.0;
    var maxDDTwrr = 0.0;
    var peakAcctMult = 1.0;
    var maxDDAcct = 0.0;
    var prevValue = 0.0;
    var dailyTwrrRets = [];
    var cashflows = [];
    var contributions = [];
    var curve = [];
    var firstBuyEd = null;

    for (var t = 0; t < win.length; t++) {
      var bar = win[t];
      var bKey = getBucketKey(bar.date, bar.epochDay, frequency);
      var cf = 0.0;
      if (bKey !== lastBucket) {
        lastBucket = bKey;
        var mult = getMultiplier(strategy, bar.fullIdx, full, signals);
        cf = amount * mult;
        var fee = cf * feeRate;
        var net = cf * (1.0 - feeRate);
        var deltaShares = net / bar.close;
        shares += deltaShares;
        invested += cf;
        totalFees += fee;
        if (firstBuyEd === null) firstBuyEd = bar.epochDay;
        cashflows.push({ epochDay: bar.epochDay, date: bar.date, amount: -cf });
        contributions.push({
          date: bar.date,
          close: bar.close,
          multiplier: mult,
          gross: cf,
          fee: fee,
          net: net,
          sharesBought: deltaShares
        });
      }

      var val = shares * bar.close;
      if (t === 0) {
        nav = cf > 0 ? (val / cf) : 1.0;
        peakNav = nav;
      } else {
        var denom = prevValue + cf;
        var stepRet = denom > 0 ? (val / denom - 1.0) : 0.0;
        nav = nav * (1.0 + stepRet);
        dailyTwrrRets.push(stepRet);
        if (nav > peakNav) peakNav = nav;
      }
      var ddTwrr = peakNav > 0 ? ((nav / peakNav - 1.0) * 100.0) : 0.0;
      if (ddTwrr < maxDDTwrr) maxDDTwrr = ddTwrr;

      var acctMult = invested > 0 ? (val / invested) : 1.0;
      if (t === 0 || acctMult > peakAcctMult) peakAcctMult = acctMult;
      var ddAcct = peakAcctMult > 0 ? ((acctMult / peakAcctMult - 1.0) * 100.0) : 0.0;
      if (ddAcct < maxDDAcct) maxDDAcct = ddAcct;

      prevValue = val;
      curve.push({
        date: bar.date,
        close: bar.close,
        invested: invested,
        value: val,
        returnPct: invested > 0 ? ((val / invested - 1.0) * 100.0) : 0.0,
        twrrNav: nav
      });
    }

    var lastBar = win[win.length - 1];
    return finalizeMetrics({
      strategy: strategy,
      frequency: frequency,
      years: years,
      feeRate: feeRate,
      tradingDays: win.length,
      startDate: win[0].date,
      endDate: lastBar.date,
      firstBuyEd: firstBuyEd !== null ? firstBuyEd : win[0].epochDay,
      endEd: lastBar.epochDay,
      invested: invested,
      finalValue: shares * lastBar.close,
      totalFees: totalFees,
      shares: shares,
      endClose: lastBar.close,
      nav: nav,
      maxDDTwrr: maxDDTwrr,
      maxDDAcct: maxDDAcct,
      dailyTwrrRets: dailyTwrrRets,
      cashflows: cashflows,
      contributions: contributions,
      curve: curve
    });
  }

  function runLumpSum(series, totalAmount, years, feeRate) {
    var amt = isFiniteNum(totalAmount) ? totalAmount : 10000.0;
    var fRate = isFiniteNum(feeRate) ? feeRate : 0.0003;
    var full = normalizeSeries(series);
    if (full.length === 0 || amt <= 0) return null;

    var win = sliceLookback(full, years);
    if (win.length === 0) return null;

    var first = win[0];
    var fee = amt * fRate;
    var net = amt * (1.0 - fRate);
    var shares = net / first.close;
    var invested = amt;
    var nav = 1.0 - fRate;
    var peakNav = nav;
    var maxDDTwrr = 0.0;
    var peakAcctMult = nav;
    var maxDDAcct = 0.0;
    var prevValue = shares * first.close;
    var dailyTwrrRets = [];
    var curve = [];

    for (var t = 0; t < win.length; t++) {
      var bar = win[t];
      var val = shares * bar.close;
      if (t > 0) {
        var stepRet = prevValue > 0 ? (val / prevValue - 1.0) : 0.0;
        nav = nav * (1.0 + stepRet);
        dailyTwrrRets.push(stepRet);
        if (nav > peakNav) peakNav = nav;
      }
      var ddTwrr = peakNav > 0 ? ((nav / peakNav - 1.0) * 100.0) : 0.0;
      if (ddTwrr < maxDDTwrr) maxDDTwrr = ddTwrr;

      var acctMult = val / invested;
      if (acctMult > peakAcctMult) peakAcctMult = acctMult;
      var ddAcct = peakAcctMult > 0 ? ((acctMult / peakAcctMult - 1.0) * 100.0) : 0.0;
      if (ddAcct < maxDDAcct) maxDDAcct = ddAcct;

      prevValue = val;
      curve.push({
        date: bar.date,
        close: bar.close,
        invested: invested,
        value: val,
        returnPct: (val / invested - 1.0) * 100.0,
        twrrNav: nav
      });
    }

    var lastBar = win[win.length - 1];
    return finalizeMetrics({
      strategy: "lump_sum",
      frequency: "lump_sum",
      years: years,
      feeRate: fRate,
      tradingDays: win.length,
      startDate: first.date,
      endDate: lastBar.date,
      firstBuyEd: first.epochDay,
      endEd: lastBar.epochDay,
      invested: invested,
      finalValue: shares * lastBar.close,
      totalFees: fee,
      shares: shares,
      endClose: lastBar.close,
      nav: nav,
      maxDDTwrr: maxDDTwrr,
      maxDDAcct: maxDDAcct,
      dailyTwrrRets: dailyTwrrRets,
      cashflows: [{ epochDay: first.epochDay, date: first.date, amount: -amt }],
      contributions: [{
        date: first.date,
        close: first.close,
        multiplier: 1.0,
        gross: amt,
        fee: fee,
        net: net,
        sharesBought: shares
      }],
      curve: curve
    });
  }

  WB.DcaEngine = {
    dateToEpochDay: dateToEpochDay,
    getBucketKey: getBucketKey,
    calcXirr: calcXirr,
    runDcaBacktest: runDcaBacktest,
    runLumpSum: runLumpSum
  };
})(typeof window !== "undefined" ? window : globalThis);
