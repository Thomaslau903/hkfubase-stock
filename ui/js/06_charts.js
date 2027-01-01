/* 06_charts.js - Theme-Dynamic Canvas K-Line, Multi-Line, Radar, SVG Helpers & Correlation Heatmap */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;

  function readCssVar(name, fallback) {
    if (typeof document === "undefined" || typeof getComputedStyle !== "function") return fallback;
    try {
      var val = getComputedStyle(document.documentElement).getPropertyValue(name);
      return val && val.trim() ? val.trim() : fallback;
    } catch (e) {
      return fallback;
    }
  }

  function getChartPalette(themeOpt) {
    var theme = U.getActiveTheme(themeOpt);
    var light = theme === "light";
    if (light) {
      return {
        theme: "light",
        bg: readCssVar("--chart-bg", "#ffffff"),
        grid: readCssVar("--chart-grid", "#ebf0f5"),
        axis: readCssVar("--chart-axis", "#475569"),
        text: readCssVar("--text-primary", "#182230"),
        muted: readCssVar("--text-muted", "#8392a5"),
        cross: readCssVar("--chart-crosshair", "#64748b"),
        labelBg: "#182230",
        labelText: "#ffffff",
        ma5: "#d97706",
        ma10: "#0069d6",
        ma20: "#7c3aed",
        ma60: "#db2777",
        bollUp: "rgba(0, 105, 214, 0.72)",
        bollMid: "rgba(100, 116, 139, 0.75)",
        bollLow: "rgba(0, 105, 214, 0.72)",
        bollFill: "rgba(0, 105, 214, 0.06)",
        dif: "#0069d6",
        dea: "#d97706",
        kdjK: "#0069d6",
        kdjD: "#d97706",
        kdjJ: "#7c3aed",
        rsi6: "#d97706",
        rsi14: "#0069d6",
        rsi24: "#7c3aed",
        radarFill: "rgba(0, 105, 214, 0.16)",
        radarStroke: "#0069d6",
        radarPoint: "#0052b3",
        seriesPalette: ["#0069d6", "#128046", "#d97706", "#7c3aed", "#cf222e", "#0e7490"]
      };
    }
    return {
      theme: "dark",
      bg: readCssVar("--chart-bg", "#0d1421"),
      grid: readCssVar("--chart-grid", "rgba(148, 163, 184, 0.13)"),
      axis: readCssVar("--chart-axis", "#7b8fa8"),
      text: readCssVar("--text-primary", "#e8eff8"),
      muted: readCssVar("--text-muted", "#6c7f99"),
      cross: readCssVar("--chart-crosshair", "rgba(226, 232, 240, 0.45)"),
      labelBg: "#334155",
      labelText: "#f8fafc",
      ma5: "#f59e0b",
      ma10: "#38bdf8",
      ma20: "#a78bfa",
      ma60: "#f472b6",
      bollUp: "rgba(56, 189, 248, 0.65)",
      bollMid: "rgba(148, 163, 184, 0.72)",
      bollLow: "rgba(56, 189, 248, 0.65)",
      bollFill: "rgba(56, 189, 248, 0.07)",
      dif: "#38bdf8",
      dea: "#f59e0b",
      kdjK: "#38bdf8",
      kdjD: "#f59e0b",
      kdjJ: "#c084fc",
      rsi6: "#f59e0b",
      rsi14: "#38bdf8",
      rsi24: "#a78bfa",
      radarFill: "rgba(56, 189, 248, 0.22)",
      radarStroke: "#38bdf8",
      radarPoint: "#7dd3fc",
      seriesPalette: ["#38bdf8", "#10b981", "#f59e0b", "#a78bfa", "#f43f5e", "#22d3ee"]
    };
  }

  function setupCanvas(canvas, w, h) {
    var dpr = Math.min(global.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.floor(w * dpr));
    canvas.height = Math.max(1, Math.floor(h * dpr));
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function createKlineChart(container, bars, seedState, opts) {
    if (!container) return null;
    var o = opts || {};
    var list = Array.isArray(bars) ? bars : [];
    if (list.length === 0) {
      container.innerHTML = '<div class="wb-empty">暂无 K 线历史数据</div>';
      return null;
    }

    var ind = WB.IndicatorsLite.calcChartIndicators(list, seedState || null, o.bollProfile || "population");
    var tc = getChartPalette(o.theme);
    var ud = U.getUpDownHex(o.market || "CN", o.colorConvention || "market_adaptive", tc.theme);
    var showMa = o.showMa !== false;
    var showBoll = o.showBoll !== false;
    var subPane = o.subPane || "MACD";

    container.innerHTML = "";
    var baseCanvas = document.createElement("canvas");
    var overCanvas = document.createElement("canvas");
    var hudEl = document.createElement("div");
    hudEl.className = "wb-chart-hud wb-num";
    container.appendChild(baseCanvas);
    container.appendChild(overCanvas);
    container.appendChild(hudEl);

    var n = list.length;
    var viewCount = Math.min(n, o.initialBars || 90);
    var viewEnd = n; // exclusive
    var viewStart = Math.max(0, viewEnd - viewCount);
    var hoverIdx = n - 1;
    var dragging = false;
    var dragStartX = 0;
    var dragStartEnd = viewEnd;

    var padL = 16;
    var padR = 66;
    var padT = 46;
    var padB = 24;

    function getGeom() {
      var rect = container.getBoundingClientRect();
      var w = Math.max(260, rect.width || container.clientWidth || 640);
      var h = Math.max(200, rect.height || container.clientHeight || 380);
      var plotW = w - padL - padR;
      var innerH = h - padT - padB;
      var mainH = Math.floor(innerH * 0.68);
      var subGap = 18;
      var subTop = padT + mainH + subGap;
      var subH = Math.max(40, innerH - mainH - subGap);
      return { w: w, h: h, plotW: plotW, mainTop: padT, mainH: mainH, subTop: subTop, subH: subH };
    }

    function updateHud(idx) {
      var i = Math.max(0, Math.min(n - 1, idx));
      var b = list[i];
      if (!b) return;
      var prevC = i > 0 ? list[i - 1].close : b.open;
      var chgPct = prevC > 0 ? ((b.close / prevC - 1) * 100) : 0;
      var cls = U.pctClass(chgPct, o.market || "CN", o.colorConvention || "market_adaptive");
      var extra = "";
      if (showMa) {
        extra += ' <span style="color:' + tc.ma5 + '">MA5:' + U.fmtNum(ind.sma5[i], 2) + '</span>' +
                 ' <span style="color:' + tc.ma20 + '">MA20:' + U.fmtNum(ind.sma20[i], 2) + '</span>';
      }
      if (subPane === "MACD") {
        extra += ' <span style="color:' + tc.dif + '">DIF:' + U.fmtNum(ind.macd.dif[i], 3) + '</span>' +
                 ' <span style="color:' + tc.dea + '">DEA:' + U.fmtNum(ind.macd.dea[i], 3) + '</span>' +
                 ' <span>HIST:' + U.fmtNum(ind.macd.hist[i], 3) + '</span>';
      } else if (subPane === "KDJ") {
        extra += ' <span style="color:' + tc.kdjK + '">K:' + U.fmtNum(ind.kdj.k[i], 1) + '</span>' +
                 ' <span style="color:' + tc.kdjD + '">D:' + U.fmtNum(ind.kdj.d[i], 1) + '</span>' +
                 ' <span style="color:' + tc.kdjJ + '">J:' + U.fmtNum(ind.kdj.j[i], 1) + '</span>';
      } else if (subPane === "RSI") {
        extra += ' <span style="color:' + tc.rsi6 + '">RSI6:' + U.fmtNum(ind.rsi.rsi6[i], 1) + '</span>' +
                 ' <span style="color:' + tc.rsi14 + '">RSI14:' + U.fmtNum(ind.rsi.rsi14[i], 1) + '</span>';
      } else {
        extra += ' <span>VOL:' + U.fmtCompact(b.volume) + '</span>';
      }
      hudEl.innerHTML =
        '<span><b>' + U.esc(b.date) + '</b></span>' +
        '<span>开:' + U.fmtNum(b.open, 2) + '</span>' +
        '<span>高:' + U.fmtNum(b.high, 2) + '</span>' +
        '<span>低:' + U.fmtNum(b.low, 2) + '</span>' +
        '<span class="' + cls + '">收:' + U.fmtNum(b.close, 2) + ' (' + U.fmtPct(chgPct, 2) + ')</span>' +
        extra;
    }

    var lastGeom = null;
    var lastRange = null;

    function drawBase() {
      var g = getGeom();
      lastGeom = g;
      var ctx = setupCanvas(baseCanvas, g.w, g.h);
      ctx.fillStyle = tc.bg;
      ctx.fillRect(0, 0, g.w, g.h);

      var cnt = Math.max(1, viewEnd - viewStart);
      var stepX = g.plotW / cnt;
      var candleW = Math.max(1.5, Math.min(14, stepX * 0.68));

      var pMin = Infinity;
      var pMax = -Infinity;
      for (var i = viewStart; i < viewEnd; i++) {
        var b = list[i];
        if (b.low < pMin) pMin = b.low;
        if (b.high > pMax) pMax = b.high;
        if (showBoll) {
          if (U.isNum(ind.boll.low[i]) && ind.boll.low[i] < pMin) pMin = ind.boll.low[i];
          if (U.isNum(ind.boll.up[i]) && ind.boll.up[i] > pMax) pMax = ind.boll.up[i];
        }
        if (showMa) {
          var mas = [ind.sma5[i], ind.sma10[i], ind.sma20[i], ind.sma60[i]];
          for (var m = 0; m < mas.length; m++) {
            if (U.isNum(mas[m])) {
              if (mas[m] < pMin) pMin = mas[m];
              if (mas[m] > pMax) pMax = mas[m];
            }
          }
        }
      }
      if (!Number.isFinite(pMin) || !Number.isFinite(pMax) || pMax <= pMin) {
        pMin = 0;
        pMax = 100;
      }
      var pPad = (pMax - pMin) * 0.06;
      pMin -= pPad;
      pMax += pPad;
      lastRange = { pMin: pMin, pMax: pMax, cnt: cnt, stepX: stepX };

      function xOf(idx) {
        return padL + (idx - viewStart + 0.5) * stepX;
      }
      function yPrice(val) {
        return g.mainTop + ((pMax - val) / (pMax - pMin)) * g.mainH;
      }

      // Main Grid & Y-axis labels
      ctx.font = "10.5px Consolas, monospace";
      ctx.strokeStyle = tc.grid;
      ctx.lineWidth = 1;
      var hLines = 4;
      for (var hl = 0; hl <= hLines; hl++) {
        var yy = g.mainTop + (g.mainH * hl) / hLines;
        var pv = pMax - ((pMax - pMin) * hl) / hLines;
        ctx.beginPath();
        ctx.moveTo(padL, yy);
        ctx.lineTo(g.w - padR, yy);
        ctx.stroke();
        ctx.fillStyle = tc.axis;
        ctx.textAlign = "left";
        ctx.fillText(pv.toFixed(2), g.w - padR + 6, yy + 3);
      }

      // BOLL fill + lines
      if (showBoll) {
        ctx.beginPath();
        var started = false;
        for (var bu = viewStart; bu < viewEnd; bu++) {
          if (U.isNum(ind.boll.up[bu])) {
            if (!started) { ctx.moveTo(xOf(bu), yPrice(ind.boll.up[bu])); started = true; }
            else ctx.lineTo(xOf(bu), yPrice(ind.boll.up[bu]));
          }
        }
        for (var bl = viewEnd - 1; bl >= viewStart; bl--) {
          if (U.isNum(ind.boll.low[bl]) && started) {
            ctx.lineTo(xOf(bl), yPrice(ind.boll.low[bl]));
          }
        }
        if (started) {
          ctx.closePath();
          ctx.fillStyle = tc.bollFill;
          ctx.fill();
        }
        drawLine(ctx, ind.boll.up, viewStart, viewEnd, xOf, yPrice, tc.bollUp, 1);
        drawLine(ctx, ind.boll.mid, viewStart, viewEnd, xOf, yPrice, tc.bollMid, 1);
        drawLine(ctx, ind.boll.low, viewStart, viewEnd, xOf, yPrice, tc.bollLow, 1);
      }

      // Candlesticks
      for (var ci = viewStart; ci < viewEnd; ci++) {
        var bar = list[ci];
        var cx = xOf(ci);
        var isUp = bar.close >= bar.open;
        var col = isUp ? ud.up : ud.down;
        ctx.strokeStyle = col;
        ctx.fillStyle = col;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(cx, yPrice(bar.high));
        ctx.lineTo(cx, yPrice(bar.low));
        ctx.stroke();
        var yO = yPrice(bar.open);
        var yC = yPrice(bar.close);
        var topY = Math.min(yO, yC);
        var bodyH = Math.max(1, Math.abs(yC - yO));
        ctx.fillRect(cx - candleW / 2, topY, candleW, bodyH);
      }

      // MA lines
      if (showMa) {
        drawLine(ctx, ind.sma5, viewStart, viewEnd, xOf, yPrice, tc.ma5, 1.3);
        drawLine(ctx, ind.sma10, viewStart, viewEnd, xOf, yPrice, tc.ma10, 1.3);
        drawLine(ctx, ind.sma20, viewStart, viewEnd, xOf, yPrice, tc.ma20, 1.4);
        drawLine(ctx, ind.sma60, viewStart, viewEnd, xOf, yPrice, tc.ma60, 1.2);
      }

      // Divider & Sub-pane label
      ctx.strokeStyle = tc.grid;
      ctx.beginPath();
      ctx.moveTo(padL, g.subTop - 2);
      ctx.lineTo(g.w - padR, g.subTop - 2);
      ctx.stroke();
      ctx.fillStyle = tc.axis;
      ctx.textAlign = "left";
      ctx.fillText(subPane, padL + 4, g.subTop + 10);

      // Sub-pane rendering
      if (subPane === "VOL") {
        var maxV = 0;
        for (var vi = viewStart; vi < viewEnd; vi++) {
          if (list[vi].volume > maxV) maxV = list[vi].volume;
        }
        if (maxV <= 0) maxV = 1;
        for (var vk = viewStart; vk < viewEnd; vk++) {
          var vb = list[vk];
          var vh = (vb.volume / maxV) * (g.subH - 10);
          ctx.fillStyle = vb.close >= vb.open ? ud.up : ud.down;
          ctx.globalAlpha = 0.72;
          ctx.fillRect(xOf(vk) - candleW / 2, g.subTop + g.subH - vh, candleW, Math.max(1, vh));
        }
        ctx.globalAlpha = 1;
        ctx.fillStyle = tc.axis;
        ctx.fillText(U.fmtCompact(maxV), g.w - padR + 6, g.subTop + 12);
      } else if (subPane === "MACD") {
        var mMax = 0.001;
        for (var mi = viewStart; mi < viewEnd; mi++) {
          var vals = [ind.macd.dif[mi], ind.macd.dea[mi], ind.macd.hist[mi]];
          for (var mv = 0; mv < 3; mv++) {
            if (U.isNum(vals[mv]) && Math.abs(vals[mv]) > mMax) mMax = Math.abs(vals[mv]);
          }
        }
        var yMacd = function (v) { return g.subTop + g.subH * 0.5 - (v / (mMax * 1.12)) * (g.subH * 0.45); };
        var yZero = yMacd(0);
        ctx.strokeStyle = tc.grid;
        ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(g.w - padR, yZero); ctx.stroke();
        for (var mh = viewStart; mh < viewEnd; mh++) {
          var hv = ind.macd.hist[mh];
          if (!U.isNum(hv)) continue;
          var yh = yMacd(hv);
          ctx.fillStyle = hv >= 0 ? ud.up : ud.down;
          ctx.globalAlpha = 0.76;
          ctx.fillRect(xOf(mh) - candleW / 2, Math.min(yh, yZero), candleW, Math.max(1, Math.abs(yh - yZero)));
        }
        ctx.globalAlpha = 1;
        drawLine(ctx, ind.macd.dif, viewStart, viewEnd, xOf, yMacd, tc.dif, 1.35);
        drawLine(ctx, ind.macd.dea, viewStart, viewEnd, xOf, yMacd, tc.dea, 1.35);
        ctx.fillStyle = tc.axis;
        ctx.fillText(mMax.toFixed(2), g.w - padR + 6, g.subTop + 12);
      } else if (subPane === "KDJ") {
        var yKdj = function (v) { return g.subTop + ((110 - Math.max(-10, Math.min(110, v))) / 120) * g.subH; };
        drawRefLine(ctx, padL, g.w - padR, yKdj(80), tc.grid);
        drawRefLine(ctx, padL, g.w - padR, yKdj(20), tc.grid);
        drawLine(ctx, ind.kdj.k, viewStart, viewEnd, xOf, yKdj, tc.kdjK, 1.3);
        drawLine(ctx, ind.kdj.d, viewStart, viewEnd, xOf, yKdj, tc.kdjD, 1.3);
        drawLine(ctx, ind.kdj.j, viewStart, viewEnd, xOf, yKdj, tc.kdjJ, 1.15);
        ctx.fillStyle = tc.axis;
        ctx.fillText("80", g.w - padR + 6, yKdj(80) + 3);
        ctx.fillText("20", g.w - padR + 6, yKdj(20) + 3);
      } else if (subPane === "RSI") {
        var yRsi = function (v) { return g.subTop + ((100 - Math.max(0, Math.min(100, v))) / 100) * g.subH; };
        drawRefLine(ctx, padL, g.w - padR, yRsi(70), tc.grid);
        drawRefLine(ctx, padL, g.w - padR, yRsi(30), tc.grid);
        drawLine(ctx, ind.rsi.rsi6, viewStart, viewEnd, xOf, yRsi, tc.rsi6, 1.15);
        drawLine(ctx, ind.rsi.rsi14, viewStart, viewEnd, xOf, yRsi, tc.rsi14, 1.45);
        drawLine(ctx, ind.rsi.rsi24, viewStart, viewEnd, xOf, yRsi, tc.rsi24, 1.15);
        ctx.fillStyle = tc.axis;
        ctx.fillText("70", g.w - padR + 6, yRsi(70) + 3);
        ctx.fillText("30", g.w - padR + 6, yRsi(30) + 3);
      }

      // X-axis date ticks (edge-aligned so leftmost/rightmost dates never clip)
      ctx.fillStyle = tc.axis;
      var tickCount = Math.min(6, cnt);
      for (var tk = 0; tk < tickCount; tk++) {
        var idx = viewStart + Math.floor((tk * (cnt - 1)) / Math.max(1, tickCount - 1));
        ctx.textAlign = tk === 0 ? "left" : (tk === tickCount - 1 ? "right" : "center");
        var tx = tk === 0 ? padL : (tk === tickCount - 1 ? g.w - padR : xOf(idx));
        ctx.fillText(list[idx].date.slice(2), tx, g.h - 6);
      }

      updateHud(hoverIdx);
    }

    function drawOverlay(mouseX, mouseY) {
      if (!lastGeom || !lastRange) return;
      var g = lastGeom;
      var ctx = setupCanvas(overCanvas, g.w, g.h);
      ctx.clearRect(0, 0, g.w, g.h);
      if (mouseX === null || mouseY === null) return;
      if (mouseX < padL || mouseX > g.w - padR || mouseY < g.mainTop || mouseY > g.subTop + g.subH) return;

      var rel = Math.floor((mouseX - padL) / lastRange.stepX);
      var idx = Math.max(viewStart, Math.min(viewEnd - 1, viewStart + rel));
      hoverIdx = idx;
      var cx = padL + (idx - viewStart + 0.5) * lastRange.stepX;

      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = tc.cross;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx, g.mainTop);
      ctx.lineTo(cx, g.subTop + g.subH);
      ctx.moveTo(padL, mouseY);
      ctx.lineTo(g.w - padR, mouseY);
      ctx.stroke();
      ctx.restore();

      if (mouseY >= g.mainTop && mouseY <= g.mainTop + g.mainH) {
        var pv = lastRange.pMax - ((mouseY - g.mainTop) / g.mainH) * (lastRange.pMax - lastRange.pMin);
        ctx.fillStyle = tc.labelBg;
        ctx.fillRect(g.w - padR + 2, mouseY - 9, padR - 4, 18);
        ctx.fillStyle = tc.labelText;
        ctx.font = "10.5px Consolas, monospace";
        ctx.textAlign = "left";
        ctx.fillText(pv.toFixed(2), g.w - padR + 6, mouseY + 3.5);
      }

      var dStr = list[idx].date;
      ctx.fillStyle = tc.labelBg;
      var pillW = 74;
      var pillX = Math.max(padL, Math.min(g.w - padR - pillW, cx - pillW / 2));
      ctx.fillRect(pillX, g.h - 20, pillW, 17);
      ctx.fillStyle = tc.labelText;
      ctx.font = "10.5px Consolas, monospace";
      ctx.textAlign = "center";
      ctx.fillText(dStr, pillX + pillW / 2, g.h - 8);

      updateHud(idx);
    }

    overCanvas.addEventListener("mousemove", function (e) {
      var rect = overCanvas.getBoundingClientRect();
      var mx = e.clientX - rect.left;
      var my = e.clientY - rect.top;
      if (dragging && lastRange) {
        var dx = mx - dragStartX;
        var shiftBars = Math.round(dx / Math.max(2, lastRange.stepX));
        var newEnd = Math.max(viewCount, Math.min(n, dragStartEnd - shiftBars));
        if (newEnd !== viewEnd) {
          viewEnd = newEnd;
          viewStart = Math.max(0, viewEnd - viewCount);
          drawBase();
        }
      }
      drawOverlay(mx, my);
    });

    overCanvas.addEventListener("mousedown", function (e) {
      var rect = overCanvas.getBoundingClientRect();
      dragging = true;
      dragStartX = e.clientX - rect.left;
      dragStartEnd = viewEnd;
    });

    var stopDrag = function () { dragging = false; };
    overCanvas.addEventListener("mouseup", stopDrag);
    overCanvas.addEventListener("mouseleave", function () {
      dragging = false;
      drawOverlay(null, null);
    });

    overCanvas.addEventListener("wheel", function (e) {
      e.preventDefault();
      var delta = e.deltaY > 0 ? 1.18 : 0.85;
      var nextCount = Math.max(20, Math.min(n, Math.round(viewCount * delta)));
      if (nextCount !== viewCount) {
        viewCount = nextCount;
        viewStart = Math.max(0, viewEnd - viewCount);
        viewEnd = Math.min(n, viewStart + viewCount);
        drawBase();
      }
    }, { passive: false });

    drawBase();
    return {
      redraw: drawBase
    };
  }

  function drawLine(ctx, arr, start, end, xOf, yOf, color, width) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width || 1.2;
    ctx.beginPath();
    var started = false;
    for (var i = start; i < end; i++) {
      var v = arr[i];
      if (U.isNum(v)) {
        if (!started) { ctx.moveTo(xOf(i), yOf(v)); started = true; }
        else ctx.lineTo(xOf(i), yOf(v));
      } else {
        started = false;
      }
    }
    ctx.stroke();
  }

  function drawRefLine(ctx, x1, x2, y, color) {
    ctx.save();
    ctx.setLineDash([3, 3]);
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(x1, y);
    ctx.lineTo(x2, y);
    ctx.stroke();
    ctx.restore();
  }

  function drawMultiLineChart(canvas, seriesList, opts) {
    if (!canvas) return;
    var o = opts || {};
    var tc = getChartPalette(o.theme);
    var rect = canvas.parentElement ? canvas.parentElement.getBoundingClientRect() : { width: 600, height: 260 };
    var w = Math.max(260, rect.width || 600);
    var h = Math.max(180, rect.height || 260);
    var ctx = setupCanvas(canvas, w, h);
    ctx.fillStyle = tc.bg;
    ctx.fillRect(0, 0, w, h);

    if (!Array.isArray(seriesList) || seriesList.length === 0) return;

    var padL = 56, padR = 24, padT = 28, padB = 26;
    var plotW = w - padL - padR;
    var plotH = h - padT - padB;

    var minY = Infinity, maxY = -Infinity, maxLen = 0;
    for (var s = 0; s < seriesList.length; s++) {
      var pts = seriesList[s].points || [];
      if (pts.length > maxLen) maxLen = pts.length;
      for (var p = 0; p < pts.length; p++) {
        if (U.isNum(pts[p].y)) {
          if (pts[p].y < minY) minY = pts[p].y;
          if (pts[p].y > maxY) maxY = pts[p].y;
        }
      }
    }
    if (!Number.isFinite(minY) || !Number.isFinite(maxY) || maxLen === 0) return;
    if (maxY === minY) { maxY += 1; minY -= 1; }
    var pad = (maxY - minY) * 0.08;
    minY -= pad; maxY += pad;

    // Grid
    ctx.font = "10.5px Consolas, monospace";
    ctx.strokeStyle = tc.grid;
    ctx.lineWidth = 1;
    for (var gl = 0; gl <= 4; gl++) {
      var yy = padT + (plotH * gl) / 4;
      var val = maxY - ((maxY - minY) * gl) / 4;
      ctx.beginPath(); ctx.moveTo(padL, yy); ctx.lineTo(w - padR, yy); ctx.stroke();
      ctx.fillStyle = tc.axis;
      ctx.textAlign = "right";
      ctx.fillText((o.yFormatter ? o.yFormatter(val) : val.toFixed(1)), padL - 6, yy + 3.5);
    }

    // Legend
    var lx = padL;
    ctx.textAlign = "left";
    for (var lg = 0; lg < seriesList.length; lg++) {
      var ser = seriesList[lg];
      var col = ser.color || tc.seriesPalette[lg % tc.seriesPalette.length];
      ctx.fillStyle = col;
      ctx.fillRect(lx, 9, 11, 3);
      ctx.fillStyle = tc.text;
      ctx.fillText(ser.label || "", lx + 15, 14);
      lx += 18 + (ser.label || "").length * 9 + 14;
    }

    // Curves
    for (var k = 0; k < seriesList.length; k++) {
      var sObj = seriesList[k];
      var arr = sObj.points || [];
      if (arr.length === 0) continue;
      ctx.strokeStyle = sObj.color || tc.seriesPalette[k % tc.seriesPalette.length];
      ctx.lineWidth = sObj.lineWidth || 2;
      if (sObj.dashed) ctx.setLineDash([4, 3]); else ctx.setLineDash([]);
      ctx.beginPath();
      var started = false;
      for (var i = 0; i < arr.length; i++) {
        if (!U.isNum(arr[i].y)) continue;
        var x = padL + (i / Math.max(1, arr.length - 1)) * plotW;
        var y = padT + ((maxY - arr[i].y) / (maxY - minY)) * plotH;
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);

    // X labels from first series (edge-aligned so rightmost date never clips)
    var refPts = seriesList[0].points || [];
    if (refPts.length > 0) {
      ctx.fillStyle = tc.axis;
      var ticks = Math.min(5, refPts.length);
      for (var t = 0; t < ticks; t++) {
        var idx = Math.floor((t * (refPts.length - 1)) / Math.max(1, ticks - 1));
        var tx = padL + (idx / Math.max(1, refPts.length - 1)) * plotW;
        ctx.textAlign = t === 0 ? "left" : (t === ticks - 1 ? "right" : "center");
        ctx.fillText(String(refPts[idx].x || "").slice(0, 10), tx, h - 6);
      }
    }
  }

  function drawRadarChart(canvas, axes, values, opts) {
    if (!canvas) return;
    var o = opts || {};
    var tc = getChartPalette(o.theme);
    var rect = canvas.parentElement ? canvas.parentElement.getBoundingClientRect() : { width: 300, height: 260 };
    var w = Math.max(220, rect.width || 300);
    var h = Math.max(200, rect.height || 260);
    var ctx = setupCanvas(canvas, w, h);
    ctx.fillStyle = tc.bg;
    ctx.fillRect(0, 0, w, h);

    var cx = w / 2;
    var cy = h / 2 + 4;
    var radius = Math.min(w, h) * 0.34;
    var count = axes.length;

    ctx.strokeStyle = tc.grid;
    ctx.lineWidth = 1;
    for (var ring = 1; ring <= 4; ring++) {
      var r = (radius * ring) / 4;
      ctx.beginPath();
      for (var i = 0; i < count; i++) {
        var ang = -Math.PI / 2 + (i * 2 * Math.PI) / count;
        var px = cx + Math.cos(ang) * r;
        var py = cy + Math.sin(ang) * r;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }

    ctx.font = "11.5px sans-serif";
    ctx.fillStyle = tc.text;
    for (var a = 0; a < count; a++) {
      var angle = -Math.PI / 2 + (a * 2 * Math.PI) / count;
      var ex = cx + Math.cos(angle) * radius;
      var ey = cy + Math.sin(angle) * radius;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(ex, ey);
      ctx.stroke();

      var lx = cx + Math.cos(angle) * (radius + 20);
      var ly = cy + Math.sin(angle) * (radius + 16);
      ctx.textAlign = Math.abs(Math.cos(angle)) < 0.2 ? "center" : (Math.cos(angle) > 0 ? "left" : "right");
      var vText = U.isNum(values[a]) ? " " + Math.round(values[a]) : " —";
      ctx.fillText(axes[a] + vText, lx, ly + 4);
    }

    ctx.beginPath();
    var pts = [];
    for (var v = 0; v < count; v++) {
      var ang2 = -Math.PI / 2 + (v * 2 * Math.PI) / count;
      var score = U.isNum(values[v]) ? Math.max(0, Math.min(100, values[v])) : 0;
      var vr = (score / 100) * radius;
      var vx = cx + Math.cos(ang2) * vr;
      var vy = cy + Math.sin(ang2) * vr;
      pts.push({ x: vx, y: vy });
      if (v === 0) ctx.moveTo(vx, vy); else ctx.lineTo(vx, vy);
    }
    ctx.closePath();
    ctx.fillStyle = tc.radarFill;
    ctx.fill();
    ctx.strokeStyle = tc.radarStroke;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = tc.radarPoint;
    for (var pt = 0; pt < pts.length; pt++) {
      ctx.beginPath();
      ctx.arc(pts[pt].x, pts[pt].y, 3, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function corrCellStyle(val, isDiag, isLight) {
    if (!U.isNum(val)) {
      return isLight
        ? "background:#f8fafc;color:#94a3b8;"
        : "background:#172336;color:#64748b;";
    }
    if (isDiag) {
      return isLight
        ? "background:#eaf3ff;color:#0052b3;font-weight:700;"
        : "background:rgba(56,189,248,0.22);color:#7dd3fc;font-weight:700;";
    }
    var clamped = Math.max(-1, Math.min(1, val));
    var t = Math.abs(clamped);
    var r, g, b;
    if (isLight) {
      if (clamped >= 0) {
        // White (#ffffff) -> Soft Red (#fecaca) -> LuCI Red (#cf222e)
        r = Math.round(255 - t * (255 - 207));
        g = Math.round(255 - t * (255 - 34));
        b = Math.round(255 - t * (255 - 46));
      } else {
        // White (#ffffff) -> Soft Blue (#bfdbfe) -> Deep Blue (#1d4ed8)
        r = Math.round(255 - t * (255 - 29));
        g = Math.round(255 - t * (255 - 78));
        b = Math.round(255 - t * (255 - 216));
      }
      var fg = t >= 0.62 ? "#ffffff" : "#182230";
      return "background:rgb(" + r + "," + g + "," + b + ");color:" + fg + ";";
    } else {
      if (clamped >= 0) {
        r = Math.round(24 + t * (220 - 24));
        g = Math.round(35 + t * (45 - 35));
        b = Math.round(54 + t * (68 - 54));
      } else {
        r = Math.round(24 + t * (37 - 24));
        g = Math.round(35 + t * (99 - 35));
        b = Math.round(54 + t * (235 - 54));
      }
      var fgD = t >= 0.48 ? "#ffffff" : "#cbd5e1";
      return "background:rgb(" + r + "," + g + "," + b + ");color:" + fgD + ";";
    }
  }

  function normalizeCorrBlock(corrMatrix, mode) {
    if (!corrMatrix || typeof corrMatrix !== "object") return null;
    var block = corrMatrix[mode] || (mode === "weekly26" ? (corrMatrix.weekly || corrMatrix.primary) : (corrMatrix.daily || corrMatrix.secondary)) || corrMatrix;
    if (!block || typeof block !== "object") return null;

    var symbols = (!Array.isArray(block) && (block.symbols || block.labels)) || corrMatrix.symbols || corrMatrix.labels || null;
    var matrix = Array.isArray(block) ? block : (block.matrix || block.values || null);
    var namesMap = (!Array.isArray(block) && block.names) || corrMatrix.names || {};

    // Support dict-of-dicts fallback: { "SH:600519": { "HK:00700": 0.4 } }
    if ((!Array.isArray(symbols) || !Array.isArray(matrix)) && typeof block === "object" && !Array.isArray(block)) {
      var dictKeys = Object.keys(block).filter(function (k) { return k.indexOf(":") > 0 && block[k] && typeof block[k] === "object"; });
      if (dictKeys.length >= 2) {
        symbols = dictKeys;
        matrix = dictKeys.map(function (rSym) {
          return dictKeys.map(function (cSym) { return U.toNum(block[rSym][cSym]); });
        });
      }
    }

    if (!Array.isArray(symbols) || symbols.length < 2 || !Array.isArray(matrix) || matrix.length < 2) {
      return null;
    }

    var highPairs = (!Array.isArray(block) && (block.highPairs || block.highCorrPairs || block.warnings)) || corrMatrix.highCorrPairs || corrMatrix.highPairs || null;
    if (!Array.isArray(highPairs)) {
      highPairs = [];
      for (var i = 0; i < symbols.length; i++) {
        for (var j = i + 1; j < symbols.length; j++) {
          var v = matrix[i] ? U.toNum(matrix[i][j]) : null;
          if (v !== null && Math.abs(v) >= 0.75) {
            highPairs.push({ a: symbols[i], b: symbols[j], corr: v });
          }
        }
      }
      highPairs.sort(function (x, y) { return Math.abs(y.corr) - Math.abs(x.corr); });
    }

    return {
      symbols: symbols,
      namesMap: namesMap,
      matrix: matrix,
      highPairs: highPairs,
      periods: (!Array.isArray(block) && (block.periods || block.sampleWeeks || block.sampleDays || block.obsCount || block.nObs)) || (mode === "weekly26" ? 26 : 60),
      timezoneNote: (!Array.isArray(block) && (block.timezoneNote || block.note)) || corrMatrix.tzLagNote || corrMatrix.timezoneNote || corrMatrix.note || null,
      isClientFallback: Boolean((!Array.isArray(block) && block.isClientFallback) || corrMatrix.isClientFallback)
    };
  }

  function renderCorrHeatmap(container, corrMatrix, mode, opts) {
    if (!container) return;
    var m = mode === "daily60" ? "daily60" : "weekly26";
    var o = opts || {};
    var tc = getChartPalette(o.theme);
    var isLight = tc.theme === "light";
    var norm = normalizeCorrBlock(corrMatrix, m);

    if (!norm) {
      container.innerHTML = '<div class="wb-empty">当前标的池不足 2 只含有效历史 K 线资产，暂无法计算跨市场相关性矩阵。</div>';
      return;
    }

    var symbols = norm.symbols;
    var namesMap = norm.namesMap || {};
    var rowNames = o.rowNames || {};
    var matrix = norm.matrix;

    function shortLabel(sym) {
      var n = (Array.isArray(namesMap) ? null : namesMap[sym]) || rowNames[sym] || "";
      var code = sym.indexOf(":") > 0 ? sym.split(":")[1] : sym;
      return n ? (n.length > 5 ? n.slice(0, 5) : n) : code;
    }

    function fullName(sym) {
      var n = (Array.isArray(namesMap) ? null : namesMap[sym]) || rowNames[sym] || "";
      return n ? (n + " (" + sym + ")") : sym;
    }

    var html = '<div class="wb-corr-wrap"><table class="wb-corr-table"><thead><tr><th class="wb-corr-rowhead">' +
      (m === "weekly26" ? "26周周频相关 (主)" : "60日日频相关 (辅)") + '</th>';
    for (var c = 0; c < symbols.length; c++) {
      html += '<th title="' + U.esc(fullName(symbols[c])) + '">' + U.esc(shortLabel(symbols[c])) + '</th>';
    }
    html += '</tr></thead><tbody>';

    for (var r = 0; r < symbols.length; r++) {
      var rSym = symbols[r];
      html += '<tr><th class="wb-corr-rowhead" title="' + U.esc(fullName(rSym)) + '">' +
        '<span>' + U.esc(shortLabel(rSym)) + '</span> <span class="wb-text-muted wb-num" style="font-size:10px">' + U.esc(rSym) + '</span></th>';
      for (var k = 0; k < symbols.length; k++) {
        var cSym = symbols[k];
        var val = matrix[r] ? U.toNum(matrix[r][k]) : null;
        var isDiag = r === k;
        var st = corrCellStyle(val, isDiag, isLight);
        var tip = fullName(rSym) + " vs " + fullName(cSym) + " : " + (val !== null ? val.toFixed(3) : "N/A");
        html += '<td class="wb-corr-cell" style="' + st + '" title="' + U.esc(tip) + '">' + (val !== null ? val.toFixed(2) : "—") + '</td>';
      }
      html += '</tr>';
    }
    html += '</tbody></table></div>';

    // Legend & Timezone Hint
    var tzNote = norm.timezoneNote || (
      m === "weekly26"
        ? "周频主矩阵（ISO 周五对齐）：消除 CN/HK/US 三市场跨时区 1 日错位噪音，适合跨市场资产配置分散度评估。"
        : "日频辅矩阵（近 60 交易日）：跨太平洋 A/港 与美股存在 1 个交易日时区错位，短线同步性仅供参考，请以周频主矩阵为准。"
    );

    html +=
      '<div class="wb-corr-legend">' +
        '<div class="wb-corr-scale"><span>-1.0 负相关</span><span class="wb-corr-gradient"></span><span>+1.0 正相关</span></div>' +
        '<div>' +
          (norm.periods ? '<span class="wb-pill wb-pill-muted wb-num">有效窗口: ' + U.esc(String(norm.periods)) + (m === "weekly26" ? " 周" : " 日") + '</span> ' : '') +
          (norm.isClientFallback ? '<span class="wb-pill wb-pill-accent">前端 K 线实时估算</span> ' : '') +
          '<span>' + U.esc(tzNote) + '</span>' +
        '</div>' +
      '</div>';

    // High-Correlation Pseudo-Diversification Warning Strip
    if (norm.highPairs && norm.highPairs.length > 0) {
      var topPairs = norm.highPairs.slice(0, 6);
      html +=
        '<div class="wb-corr-warn-strip">' +
          '<strong>⚠ 高相关性伪分散警示 (|r| ≥ 0.75)：</strong>' +
          topPairs.map(function (p) {
            var symA = p.a || p.symbolA || p.sym1 || "";
            var symB = p.b || p.symbolB || p.sym2 || "";
            var cv = U.toNum(p.corr !== undefined ? p.corr : p.value);
            return '<span class="wb-pill wb-pill-amber wb-num">' + U.esc(shortLabel(symA) + " ↔ " + shortLabel(symB)) + ' (' + (cv !== null ? cv.toFixed(2) : "—") + ')</span>';
          }).join(" ") +
        '</div>';
    } else {
      html +=
        '<div style="margin-top:8px;font-size:11.5px;color:var(--color-green)">✓ 当前自选池未检测到 |r| ≥ 0.75 的高度冗余同向标的，跨市场分散度良好。</div>';
    }

    container.innerHTML = html;
  }

  WB.Charts = {
    getChartPalette: getChartPalette,
    createKlineChart: createKlineChart,
    drawMultiLineChart: drawMultiLineChart,
    drawRadarChart: drawRadarChart,
    renderCorrHeatmap: renderCorrHeatmap
  };
})(typeof window !== "undefined" ? window : globalThis);
