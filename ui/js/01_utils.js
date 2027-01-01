/* 01_utils.js - Pure Formatting, FX, Color Convention & Safety Utilities */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});

  var CCY_SYMBOL = {
    CNY: "¥",
    RMB: "¥",
    HKD: "HK$",
    USD: "$",
    EUR: "€"
  };

  function isNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function toNum(v) {
    if (isNum(v)) return v;
    if (typeof v === "string" && v.trim() !== "") {
      var n = Number(v);
      return Number.isFinite(n) ? n : null;
    }
    return null;
  }

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getPath(obj, path, fallback) {
    if (!obj || typeof obj !== "object") return fallback;
    var parts = String(path).split(".");
    var cur = obj;
    for (var i = 0; i < parts.length; i++) {
      if (cur === null || cur === undefined || typeof cur !== "object") return fallback;
      cur = cur[parts[i]];
    }
    return cur === undefined ? fallback : cur;
  }

  function ccySymbol(ccy) {
    return CCY_SYMBOL[String(ccy || "").toUpperCase()] || (ccy ? ccy + " " : "");
  }

  function fmtNum(v, digits) {
    var n = toNum(v);
    if (n === null) return "—";
    var d = typeof digits === "number" ? digits : 2;
    return n.toLocaleString("en-US", {
      minimumFractionDigits: d,
      maximumFractionDigits: d
    });
  }

  function fmtPrice(v, market, assetType) {
    var n = toNum(v);
    if (n === null) return "—";
    var d = 2;
    if (assetType === "ETF" || (market === "HK" && Math.abs(n) < 20)) d = 3;
    if (Math.abs(n) < 1 && Math.abs(n) > 0) d = 4;
    return fmtNum(n, d);
  }

  function fmtPct(v, digits, withSign) {
    var n = toNum(v);
    if (n === null) return "—";
    var d = typeof digits === "number" ? digits : 2;
    var sign = withSign === false ? "" : (n > 0 ? "+" : "");
    return sign + n.toFixed(d) + "%";
  }

  function fmtSigned(v, digits) {
    var n = toNum(v);
    if (n === null) return "—";
    var d = typeof digits === "number" ? digits : 2;
    return (n > 0 ? "+" : "") + fmtNum(n, d);
  }

  function fmtCompact(v, ccy) {
    var n = toNum(v);
    if (n === null) return "—";
    var prefix = ccy ? ccySymbol(ccy) : "";
    var abs = Math.abs(n);
    var sign = n < 0 ? "-" : "";
    if (abs >= 1e12) return sign + prefix + (abs / 1e12).toFixed(2) + "万亿";
    if (abs >= 1e8) return sign + prefix + (abs / 1e8).toFixed(2) + "亿";
    if (abs >= 1e4) return sign + prefix + (abs / 1e4).toFixed(2) + "万";
    return sign + prefix + fmtNum(abs, 2);
  }

  function fmtMoney(v, ccy, digits) {
    var n = toNum(v);
    if (n === null) return "—";
    var prefix = ccy ? ccySymbol(ccy) : "";
    var sign = n < 0 ? "-" : "";
    return sign + prefix + fmtNum(Math.abs(n), typeof digits === "number" ? digits : 2);
  }

  function fmtSignedMoney(v, ccy, digits) {
    var n = toNum(v);
    if (n === null) return "—";
    var prefix = ccy ? ccySymbol(ccy) : "";
    var sign = n > 0 ? "+" : (n < 0 ? "-" : "");
    return sign + prefix + fmtNum(Math.abs(n), typeof digits === "number" ? digits : 2);
  }

  function maskMoney(formatted, privacyMode) {
    if (!privacyMode) return formatted;
    if (formatted === "—" || formatted === "") return "—";
    return '<span class="wb-privacy-mask">****</span>';
  }

  function convertAmount(amount, fromCcy, toCcy, fxRates) {
    var n = toNum(amount);
    if (n === null) return null;
    var f = String(fromCcy || "").toUpperCase();
    var t = String(toCcy || "").toUpperCase();
    if (!t || t === "NATIVE" || !f || f === t) return n;
    var matrix = fxRates && fxRates.matrix ? fxRates.matrix : null;
    if (matrix && matrix[f] && isNum(matrix[f][t])) {
      return n * matrix[f][t];
    }
    if (matrix && matrix.USD && isNum(matrix.USD[f]) && isNum(matrix.USD[t]) && matrix.USD[f] > 0) {
      return (n / matrix.USD[f]) * matrix.USD[t];
    }
    return n;
  }

  function resolveUpIsRed(market, convention) {
    if (convention === "cn_red_up") return true;
    if (convention === "intl_green_up" || convention === "us_green_up") return false;
    // market_adaptive: CN & HK red-up, US green-up
    return market !== "US";
  }

  function pctClass(val, market, convention) {
    var n = toNum(val);
    if (n === null || n === 0) return "wb-flat";
    var upRed = resolveUpIsRed(market, convention);
    if (n > 0) return upRed ? "wb-up-red" : "wb-up-green";
    return upRed ? "wb-down-green" : "wb-down-red";
  }

  function getActiveTheme(themeOpt) {
    if (themeOpt === "light" || themeOpt === "dark") return themeOpt;
    if (typeof document !== "undefined" && document.documentElement) {
      var attr = document.documentElement.getAttribute("data-theme");
      if (attr === "light" || attr === "dark") return attr;
    }
    return "light";
  }

  function getUpDownHex(market, convention, theme) {
    var isLight = getActiveTheme(theme) === "light";
    var red = isLight ? "#cf222e" : "#f43f5e";
    var green = isLight ? "#128046" : "#10b981";
    var upRed = resolveUpIsRed(market, convention);
    return {
      up: upRed ? red : green,
      down: upRed ? green : red
    };
  }

  function calcBoardLotCost(row) {
    if (!row || row.market !== "HK") return null;
    var q = row.quote || {};
    var price = toNum(q.price);
    var lot = toNum(q.boardLot);
    if (price === null || lot === null || lot <= 0) return null;
    return {
      boardLot: Math.round(lot),
      cost: price * lot,
      currency: q.currency || row.currency || "HKD"
    };
  }

  function marketLabel(mkt) {
    if (mkt === "CN") return "A股";
    if (mkt === "HK") return "港股";
    if (mkt === "US") return "美股";
    return mkt || "—";
  }

  function marketBadgeClass(mkt) {
    if (mkt === "CN") return "wb-pill-red";
    if (mkt === "HK") return "wb-pill-purple";
    if (mkt === "US") return "wb-pill-accent";
    return "wb-pill-muted";
  }

  function sessionLabel(st) {
    var map = {
      TRADING: "盘中",
      OPEN: "盘中",
      LUNCH_BREAK: "午休",
      PRE: "盘前",
      POST: "盘后",
      CLOSED: "休市",
      HALTED: "停牌"
    };
    return map[String(st || "").toUpperCase()] || "休市";
  }

  function sessionPillClass(st) {
    var s = String(st || "").toUpperCase();
    if (s === "TRADING" || s === "OPEN") return "wb-pill-live";
    if (s === "PRE" || s === "POST" || s === "LUNCH_BREAK") return "wb-pill-amber";
    return "wb-pill-muted";
  }

  function debounce(fn, waitMs) {
    var timer = null;
    return function () {
      var ctx = this;
      var args = arguments;
      if (timer) clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(ctx, args); }, waitMs);
    };
  }

  function downloadTextFile(filename, content, mimeType) {
    var blob = new Blob([content], { type: mimeType || "text/plain;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 100);
  }

  WB.Utils = {
    isNum: isNum,
    toNum: toNum,
    esc: esc,
    getPath: getPath,
    ccySymbol: ccySymbol,
    fmtNum: fmtNum,
    fmtPrice: fmtPrice,
    fmtPct: fmtPct,
    fmtSigned: fmtSigned,
    fmtCompact: fmtCompact,
    fmtMoney: fmtMoney,
    fmtSignedMoney: fmtSignedMoney,
    maskMoney: maskMoney,
    convertAmount: convertAmount,
    resolveUpIsRed: resolveUpIsRed,
    pctClass: pctClass,
    getActiveTheme: getActiveTheme,
    getUpDownHex: getUpDownHex,
    calcBoardLotCost: calcBoardLotCost,
    marketLabel: marketLabel,
    marketBadgeClass: marketBadgeClass,
    sessionLabel: sessionLabel,
    sessionPillClass: sessionPillClass,
    debounce: debounce,
    downloadTextFile: downloadTextFile
  };
})(typeof window !== "undefined" ? window : globalThis);
