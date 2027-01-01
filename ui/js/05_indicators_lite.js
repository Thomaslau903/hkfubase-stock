/* 05_indicators_lite.js - Exact 6-Family Chart Indicator Engine with chartSeedState (Zero DOM) */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function unwrapSeed(seedState) {
    if (!seedState || typeof seedState !== "object") return null;
    if (seedState.daily && typeof seedState.daily === "object" && !seedState.ema) {
      return seedState.daily;
    }
    return seedState;
  }

  function extractRmaSeed(seed, period) {
    if (!seed || !seed.rsiRma || typeof seed.rsiRma !== "object") return null;
    var entry = seed.rsiRma[String(period)];
    if (!entry) return null;
    if (Array.isArray(entry) && entry.length >= 2 && isFiniteNum(entry[0]) && isFiniteNum(entry[1])) {
      return [entry[0], entry[1]];
    }
    if (typeof entry === "object" && isFiniteNum(entry.avgGain) && isFiniteNum(entry.avgLoss)) {
      return [entry.avgGain, entry.avgLoss];
    }
    return null;
  }

  function calcRsiFromAvg(avgGain, avgLoss) {
    if (avgGain === 0 && avgLoss === 0) return 50.0;
    if (avgLoss === 0) return 100.0;
    if (avgGain === 0) return 0.0;
    return 100.0 - 100.0 / (1.0 + avgGain / avgLoss);
  }

  function calcSmaSeries(extCloses, offset, n, period) {
    var out = new Array(n);
    for (var t = 0; t < n; t++) {
      var endIdx = offset + t;
      if (endIdx + 1 < period) {
        out[t] = null;
        continue;
      }
      var sum = 0;
      var valid = true;
      for (var k = endIdx - period + 1; k <= endIdx; k++) {
        var v = extCloses[k];
        if (!isFiniteNum(v)) {
          valid = false;
          break;
        }
        sum += v;
      }
      out[t] = valid ? sum / period : null;
    }
    return out;
  }

  function calcBollSeries(extCloses, offset, n, sma20, bollProfile) {
    var mid = new Array(n);
    var up = new Array(n);
    var low = new Array(n);
    var denom = bollProfile === "sample" ? 19 : 20;
    for (var t = 0; t < n; t++) {
      var m = sma20[t];
      var endIdx = offset + t;
      if (!isFiniteNum(m) || endIdx + 1 < 20) {
        mid[t] = null;
        up[t] = null;
        low[t] = null;
        continue;
      }
      var sqSum = 0;
      var valid = true;
      for (var k = endIdx - 19; k <= endIdx; k++) {
        var v = extCloses[k];
        if (!isFiniteNum(v)) {
          valid = false;
          break;
        }
        var diff = v - m;
        sqSum += diff * diff;
      }
      if (!valid) {
        mid[t] = null;
        up[t] = null;
        low[t] = null;
      } else {
        var std = Math.sqrt(sqSum / denom);
        mid[t] = m;
        up[t] = m + 2.0 * std;
        low[t] = m - 2.0 * std;
      }
    }
    return { mid: mid, up: up, low: low };
  }

  function calcEmaSeries(closes, period, seedVal) {
    var n = closes.length;
    var out = new Array(n);
    if (n === 0) return out;
    var alpha = 2.0 / (period + 1.0);
    var oneMinus = 1.0 - alpha;
    var prev = isFiniteNum(seedVal) ? seedVal : null;
    for (var t = 0; t < n; t++) {
      var c = closes[t];
      if (!isFiniteNum(c)) {
        out[t] = null;
        continue;
      }
      if (prev === null) {
        prev = c;
      } else {
        prev = alpha * c + oneMinus * prev;
      }
      out[t] = prev;
    }
    return out;
  }

  function calcMacdSeries(ema12, ema26, seedDea) {
    var n = ema12.length;
    var dif = new Array(n);
    var dea = new Array(n);
    var hist = new Array(n);
    var prevDea = isFiniteNum(seedDea) ? seedDea : null;
    for (var t = 0; t < n; t++) {
      var e12 = ema12[t];
      var e26 = ema26[t];
      if (!isFiniteNum(e12) || !isFiniteNum(e26)) {
        dif[t] = null;
        dea[t] = null;
        hist[t] = null;
        continue;
      }
      var dVal = e12 - e26;
      dif[t] = dVal;
      if (prevDea === null) {
        prevDea = dVal;
      } else {
        prevDea = 0.2 * dVal + 0.8 * prevDea;
      }
      dea[t] = prevDea;
      hist[t] = 2.0 * (dVal - prevDea);
    }
    return { dif: dif, dea: dea, hist: hist };
  }

  function calcKdjSeries(closes, highs, lows, seed) {
    var n = closes.length;
    var kArr = new Array(n);
    var dArr = new Array(n);
    var jArr = new Array(n);
    if (n === 0) return { k: kArr, d: dArr, j: jArr };

    var preH = [];
    var preL = [];
    if (seed) {
      if (Array.isArray(seed.recentHighs8)) preH = seed.recentHighs8;
      else if (Array.isArray(seed.kdjWindowHighs)) preH = seed.kdjWindowHighs;
      if (Array.isArray(seed.recentLows8)) preL = seed.recentLows8;
      else if (Array.isArray(seed.kdjWindowLows)) preL = seed.kdjWindowLows;
    }

    var extH = preH.concat(highs);
    var extL = preL.concat(lows);
    var hOffset = preH.length;
    var lOffset = preL.length;

    var prevK = (seed && seed.kdj && isFiniteNum(seed.kdj.k)) ? seed.kdj.k : 50.0;
    var prevD = (seed && seed.kdj && isFiniteNum(seed.kdj.d)) ? seed.kdj.d : 50.0;

    for (var t = 0; t < n; t++) {
      var c = closes[t];
      if (!isFiniteNum(c)) {
        kArr[t] = null;
        dArr[t] = null;
        jArr[t] = null;
        continue;
      }
      var hEnd = hOffset + t;
      var hStart = Math.max(0, hEnd - 8);
      var lEnd = lOffset + t;
      var lStart = Math.max(0, lEnd - 8);

      var hhv = -Infinity;
      var llv = Infinity;
      for (var i = hStart; i <= hEnd; i++) {
        if (isFiniteNum(extH[i]) && extH[i] > hhv) hhv = extH[i];
      }
      for (var j = lStart; j <= lEnd; j++) {
        if (isFiniteNum(extL[j]) && extL[j] < llv) llv = extL[j];
      }
      if (!Number.isFinite(hhv) || !Number.isFinite(llv)) {
        kArr[t] = null;
        dArr[t] = null;
        jArr[t] = null;
        continue;
      }
      var rsv = (hhv === llv) ? 50.0 : ((c - llv) / (hhv - llv)) * 100.0;
      var kVal = (2.0 / 3.0) * prevK + (1.0 / 3.0) * rsv;
      var dVal = (2.0 / 3.0) * prevD + (1.0 / 3.0) * kVal;
      var jVal = 3.0 * kVal - 2.0 * dVal;
      kArr[t] = kVal;
      dArr[t] = dVal;
      jArr[t] = jVal;
      prevK = kVal;
      prevD = dVal;
    }
    return { k: kArr, d: dArr, j: jArr };
  }

  function calcRsiSingle(closes, period, seed) {
    var n = closes.length;
    var out = new Array(n);
    if (n === 0) return out;

    var rmaSeed = extractRmaSeed(seed, period);
    var seedPrevClose = (seed && isFiniteNum(seed.prevClose)) ? seed.prevClose : null;

    if (rmaSeed !== null && seedPrevClose !== null) {
      var avgG = rmaSeed[0];
      var avgL = rmaSeed[1];
      var prevC = seedPrevClose;
      for (var t = 0; t < n; t++) {
        var c = closes[t];
        if (!isFiniteNum(c) || !isFiniteNum(prevC)) {
          out[t] = null;
          prevC = c;
          continue;
        }
        var d = c - prevC;
        var g = d > 0 ? d : 0.0;
        var l = d < 0 ? -d : 0.0;
        avgG = (avgG * (period - 1) + g) / period;
        avgL = (avgL * (period - 1) + l) / period;
        out[t] = calcRsiFromAvg(avgG, avgL);
        prevC = c;
      }
      return out;
    }

    // Cold start without seed: Wilder RMA starting at t = period
    var avgGain = null;
    var avgLoss = null;
    for (var i = 0; i < n; i++) {
      if (i < period) {
        out[i] = null;
        continue;
      }
      if (i === period) {
        var sumG = 0.0;
        var sumL = 0.0;
        var valid = true;
        for (var k = 1; k <= period; k++) {
          if (!isFiniteNum(closes[k]) || !isFiniteNum(closes[k - 1])) {
            valid = false;
            break;
          }
          var diff = closes[k] - closes[k - 1];
          if (diff > 0) sumG += diff;
          else if (diff < 0) sumL += -diff;
        }
        if (!valid) {
          out[i] = null;
          continue;
        }
        avgGain = sumG / period;
        avgLoss = sumL / period;
        out[i] = calcRsiFromAvg(avgGain, avgLoss);
      } else {
        if (avgGain === null || !isFiniteNum(closes[i]) || !isFiniteNum(closes[i - 1])) {
          out[i] = null;
          continue;
        }
        var delta = closes[i] - closes[i - 1];
        var gain = delta > 0 ? delta : 0.0;
        var loss = delta < 0 ? -delta : 0.0;
        avgGain = (avgGain * (period - 1) + gain) / period;
        avgLoss = (avgLoss * (period - 1) + loss) / period;
        out[i] = calcRsiFromAvg(avgGain, avgLoss);
      }
    }
    return out;
  }

  function calcChartIndicators(bars, seedState, bollProfile) {
    var list = Array.isArray(bars) ? bars : [];
    var n = list.length;
    var seed = unwrapSeed(seedState);
    var profile = bollProfile === "sample" ? "sample" : "population";

    var closes = new Array(n);
    var highs = new Array(n);
    var lows = new Array(n);
    for (var i = 0; i < n; i++) {
      var b = list[i] || {};
      closes[i] = isFiniteNum(b.close) ? b.close : null;
      highs[i] = isFiniteNum(b.high) ? b.high : closes[i];
      lows[i] = isFiniteNum(b.low) ? b.low : closes[i];
    }

    var preCloses = [];
    if (seed) {
      if (Array.isArray(seed.recentCloses59)) preCloses = seed.recentCloses59;
      else if (Array.isArray(seed.recentCloses19)) preCloses = seed.recentCloses19;
    }
    var extCloses = preCloses.concat(closes);
    var offset = preCloses.length;

    var sma5 = calcSmaSeries(extCloses, offset, n, 5);
    var sma10 = calcSmaSeries(extCloses, offset, n, 10);
    var sma20 = calcSmaSeries(extCloses, offset, n, 20);
    var sma60 = calcSmaSeries(extCloses, offset, n, 60);

    var boll = calcBollSeries(extCloses, offset, n, sma20, profile);

    var seedE12 = (seed && seed.ema && isFiniteNum(seed.ema["12"])) ? seed.ema["12"] : null;
    var seedE26 = (seed && seed.ema && isFiniteNum(seed.ema["26"])) ? seed.ema["26"] : null;
    var ema12 = calcEmaSeries(closes, 12, seedE12);
    var ema26 = calcEmaSeries(closes, 26, seedE26);

    var seedDea = (seed && isFiniteNum(seed.macdDea)) ? seed.macdDea : null;
    var macd = calcMacdSeries(ema12, ema26, seedDea);

    var kdj = calcKdjSeries(closes, highs, lows, seed);

    var rsi = {
      rsi6: calcRsiSingle(closes, 6, seed),
      rsi12: calcRsiSingle(closes, 12, seed),
      rsi14: calcRsiSingle(closes, 14, seed),
      rsi24: calcRsiSingle(closes, 24, seed)
    };

    return {
      sma5: sma5,
      sma10: sma10,
      sma20: sma20,
      sma60: sma60,
      ema12: ema12,
      ema26: ema26,
      boll: boll,
      macd: macd,
      kdj: kdj,
      rsi: rsi
    };
  }

  WB.IndicatorsLite = {
    calcChartIndicators: calcChartIndicators
  };
})(typeof window !== "undefined" ? window : globalThis);
