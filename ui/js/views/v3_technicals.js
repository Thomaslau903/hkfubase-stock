/* v3_technicals.js - Interactive Dual-Layer K-Line Workbench, Choppiness Regime Badge & Core 26 Indicators */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var rows = A.getRows(board);
    if (rows.length === 0) {
      container.innerHTML = '<div class="wb-empty">暂无标的与 K 线数据</div>';
      return;
    }

    var selSym = ui.selectedSymbol || rows[0].symbol;
    var row = A.getRowBySymbol(board, selSym) || rows[0];
    selSym = row.symbol;
    var bars = A.getKlineBars(board, selSym);
    var bollProfile = U.getPath(st, "config.settings.bollProfile", U.getPath(row, "indicators.boll.profile", "population"));
    var deg = A.getDegradationFlags(row);
    var ind = row.indicators || {};
    var ts = A.getTechSummary(row);

    var choppyBadgeHtml = "";
    if (ts.isChoppy) {
      choppyBadgeHtml =
        '<span class="wb-pill wb-pill-choppy" title="低趋势线性拟合度，趋势类均线/MACD信号权重自动折半防震荡打脸">' +
          '[震荡市 CHOPPY · 信号折半]' + (ts.r2 !== null ? (' · R²=' + ts.r2.toFixed(2)) : '') +
        '</span>';
    } else if (ts.r2 !== null) {
      choppyBadgeHtml = '<span class="wb-pill wb-pill-muted wb-num" title="趋势线性回归决定系数 R²">趋势 R²=' + ts.r2.toFixed(2) + '</span>';
    }

    var html =
      '<div class="wb-toolbar">' +
        '<div class="wb-chip-group">' +
          '<select id="wb-tech-sym" class="wb-select" style="min-width:220px">' +
            rows.map(function (r) {
              return '<option value="' + U.esc(r.symbol) + '"' + (r.symbol === selSym ? " selected" : "") + '>' +
                U.esc(r.symbol + " · " + (r.name || "")) + '</option>';
            }).join("") +
          '</select>' +
          '<span class="wb-pill ' + U.marketBadgeClass(row.market) + '">' + U.esc(U.marketLabel(row.market)) + '</span>' +
          '<span class="wb-pill wb-pill-muted">复权: ' + U.esc(U.getPath(row, "klineMeta.adjustMethod", "—")) + '</span>' +
          '<span class="wb-pill wb-pill-accent">BOLL: ' + U.esc(bollProfile === "sample" ? "sample (ddof=1)" : "population (ddof=0)") + '</span>' +
          (row.chartSeedState ? '<span class="wb-pill wb-pill-live" title="250根裁剪零误差递推已启用">SeedState 零误差</span>' : '') +
        '</div>' +
        '<div class="wb-chip-group">' +
          '<button type="button" class="wb-chip' + (ui.techOverlayMa ? " active" : "") + '" id="wb-tog-ma">MA均线</button>' +
          '<button type="button" class="wb-chip' + (ui.techOverlayBoll ? " active" : "") + '" id="wb-tog-boll">BOLL布林</button>' +
          ['MACD', 'VOL', 'KDJ', 'RSI'].map(function (sp) {
            return '<button type="button" class="wb-chip' + (ui.techSubPane === sp ? " active" : "") + '" data-subpane="' + sp + '">' + sp + '</button>';
          }).join("") +
        '</div>' +
      '</div>';

    if (deg.unadjusted) {
      html += '<div class="wb-alert-banner wb-banner-unadjusted" style="margin-bottom:10px"><span class="wb-banner-icon">⚠</span><div><strong>K线未复权警告：</strong>当前标的 K 线降级为 <code>unadjusted</code> 不复权口径，技术指标与均线可能受除权缺口干扰。</div></div>';
    }
    if (deg.isStale) {
      html += '<div class="wb-alert-banner wb-banner-stale" style="margin-bottom:10px"><span class="wb-banner-icon">⚠</span><div><strong>缓存降级警示：</strong>当前标的行情或 K 线来自本地缓存（isStale=true），非最新实盘快照。</div></div>';
    }

    html +=
      '<div class="wb-card" style="margin-bottom:14px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">' + U.esc((row.name || row.symbol) + " (" + row.symbol + ")") + ' · 日K线互动图表（滚轮缩放 / 拖拽平移 / 十字准星）</h3>' +
          '<div class="wb-chip-group">' +
            choppyBadgeHtml +
            '<span class="wb-pill wb-pill-accent">综合评估: ' + U.esc(ts.label) + (ts.score !== null ? " (" + Math.round(ts.score) + ")" : "") + '</span>' +
            (ts.weeklyResonance ? '<span class="wb-pill wb-pill-purple">日周共振: ' + U.esc(String(ts.weeklyResonance)) + '</span>' : '') +
          '</div>' +
        '</div>' +
        '<div id="wb-kline-stage" class="wb-chart-box"></div>' +
      '</div>';

    var tiles = [
      { k: "MA5 / MA20", v: U.fmtNum(U.getPath(ind, "sma.sma5", ind.sma5), 2) + " / " + U.fmtNum(U.getPath(ind, "sma.sma20", ind.sma20), 2) },
      { k: "MA60 / MA250", v: U.fmtNum(U.getPath(ind, "sma.sma60", ind.sma60), 2) + " / " + U.fmtNum(U.getPath(ind, "sma.sma250", ind.sma250), 2) },
      { k: "均线排列", v: String(U.getPath(ind, "maAlignment.maAlignment", ind.maAlignment || "—")) },
      { k: "年线偏离 BIAS250", v: U.fmtPct(U.getPath(ind, "bias.bias250", ind.bias250), 2) },
      { k: "MACD (DIF/DEA/HIST)", v: U.fmtNum(U.getPath(ind, "macd.dif"), 2) + " / " + U.fmtNum(U.getPath(ind, "macd.dea"), 2) + " / " + U.fmtNum(U.getPath(ind, "macd.hist"), 2) },
      { k: "MACD 信号", v: String(U.getPath(ind, "macd.signal", "—")) },
      { k: "RSI(6 / 14 / 24)", v: U.fmtNum(U.getPath(ind, "rsi.rsi6", ind.rsi6), 1) + " / " + U.fmtNum(U.getPath(ind, "rsi.rsi14", ind.rsi14), 1) + " / " + U.fmtNum(U.getPath(ind, "rsi.rsi24", ind.rsi24), 1) },
      { k: "KDJ (K / D / J)", v: U.fmtNum(U.getPath(ind, "kdj.k"), 1) + " / " + U.fmtNum(U.getPath(ind, "kdj.d"), 1) + " / " + U.fmtNum(U.getPath(ind, "kdj.j"), 1) },
      { k: "BOLL %B / 带宽", v: U.fmtNum(U.getPath(ind, "boll.pctB"), 2) + " / " + U.fmtPct(U.getPath(ind, "boll.bandwidthPct"), 2, false) },
      { k: "ATR(14) / 占比", v: U.fmtNum(U.getPath(ind, "atr14.atr14", ind.atr14), 2) + " / " + U.fmtPct(U.getPath(ind, "atr14.atrPct", ind.atrPct), 2, false) },
      { k: "ADX(14) / +DI / -DI", v: U.fmtNum(U.getPath(ind, "dmi.adx14"), 1) + " / " + U.fmtNum(U.getPath(ind, "dmi.plusDi"), 1) + " / " + U.fmtNum(U.getPath(ind, "dmi.minusDi"), 1) },
      { k: "趋势 R² / 震荡判定", v: (ts.r2 !== null ? ts.r2.toFixed(2) : "—") + " · " + (ts.isChoppy ? "震荡折半" : "正常趋势") },
      { k: "VWAP20 / 偏离", v: U.fmtNum(U.getPath(ind, "vwap20.vwap20", ind.vwap20), 2) + " / " + U.fmtPct(U.getPath(ind, "vwap20.vwapBiasPct", ind.vwapBiasPct), 2) },
      { k: "MFI(14) / CMF(20)", v: U.fmtNum(U.getPath(ind, "mfi14.mfi14", ind.mfi14), 1) + " / " + U.fmtNum(U.getPath(ind, "cmf20.cmf20", ind.cmf20), 3) },
      { k: "OBV 20日斜率", v: U.fmtPct(U.getPath(ind, "obv.obvSlope20Pct", ind.obvSlope20Pct), 2) },
      { k: "量比 (5日 / 盘中)", v: U.fmtNum(U.getPath(ind, "volumeRatio.volRatio5", ind.volRatio5), 2) + " / " + U.fmtNum(U.getPath(ind, "volumeRatio.intradayVolRatio", ind.intradayVolRatio), 2) },
      { k: "区间涨跌 (20D / 60D / YTD)", v: U.fmtPct(U.getPath(ind, "returns.ret20d", ind.ret20d), 1) + " / " + U.fmtPct(U.getPath(ind, "returns.ret60d", ind.ret60d), 1) + " / " + U.fmtPct(U.getPath(ind, "returns.ytdRet", ind.ytdRet), 1) },
      { k: "波动率 HV20 / HV60", v: U.fmtPct(U.getPath(ind, "historicalVolatility.hv20", ind.hv20), 1, false) + " / " + U.fmtPct(U.getPath(ind, "historicalVolatility.hv60", ind.hv60), 1, false) },
      { k: "52周位置 / 距高点回撤", v: U.fmtPct(U.getPath(ind, "range52w.pos52wPct", ind.pos52wPct), 1, false) + " / " + U.fmtPct(U.getPath(ind, "range52w.ddFrom52wHighPct", ind.ddFrom52wHighPct), 1) },
      { k: "250日最大回撤 / Sharpe", v: U.fmtPct(U.getPath(ind, "maxDd250Pct.maxDd250Pct", ind.maxDd250Pct), 1) + " / " + U.fmtNum(U.getPath(ind, "sharpe250.sharpe250", ind.sharpe250), 2) },
      { k: "相对强弱 RS60 / Beta250", v: U.fmtPct(U.getPath(ind, "relativeStrength.rs60", ind.rs60), 1) + " / " + U.fmtNum(U.getPath(ind, "betaCorr.beta250", ind.beta250), 2) },
      { k: "支撑位 / 阻力位 (20日)", v: U.fmtNum(U.getPath(ind, "pivots.support20", ind.support20), 2) + " / " + U.fmtNum(U.getPath(ind, "pivots.resistance20", ind.resistance20), 2) },
      { k: "背离信号", v: U.getPath(ind, "divergence.bullish") ? "底背离" : (U.getPath(ind, "divergence.bearish") ? "顶背离" : "无") }
    ];

    html +=
      '<div class="wb-card">' +
        '<div class="wb-card-header"><h3 class="wb-card-title">Core 26 技术指标矩阵</h3><span class="wb-text-muted">区间 ' + U.esc(U.getPath(row, "klineMeta.startDate", "—")) + ' ~ ' + U.esc(U.getPath(row, "klineMeta.endDate", "—")) + ' (' + U.esc(String(U.getPath(row, "klineMeta.count", bars.length))) + ' 根)</span></div>' +
        '<div class="wb-ind-grid">' +
          tiles.map(function (t) {
            return '<div class="wb-ind-tile"><div class="wb-ind-name">' + U.esc(t.k) + '</div><div class="wb-ind-val wb-num">' + U.esc(t.v) + '</div></div>';
          }).join("") +
        '</div>' +
      '</div>';

    container.innerHTML = html;

    var stage = container.querySelector("#wb-kline-stage");
    WB.Charts.createKlineChart(stage, bars, row.chartSeedState, {
      bollProfile: bollProfile,
      theme: ui.theme,
      market: row.market,
      colorConvention: ui.colorConvention,
      showMa: ui.techOverlayMa,
      showBoll: ui.techOverlayBoll,
      subPane: ui.techSubPane
    });

    var symSel = container.querySelector("#wb-tech-sym");
    if (symSel) {
      symSel.addEventListener("change", function () {
        WB.State.setUi({ selectedSymbol: symSel.value });
      });
    }
    var togMa = container.querySelector("#wb-tog-ma");
    if (togMa) togMa.addEventListener("click", function () { WB.State.setUi({ techOverlayMa: !ui.techOverlayMa }); });
    var togBoll = container.querySelector("#wb-tog-boll");
    if (togBoll) togBoll.addEventListener("click", function () { WB.State.setUi({ techOverlayBoll: !ui.techOverlayBoll }); });
    container.querySelectorAll("[data-subpane]").forEach(function (btn) {
      btn.addEventListener("click", function () { WB.State.setUi({ techSubPane: btn.getAttribute("data-subpane") }); });
    });
  }

  WB.Views = WB.Views || {};
  WB.Views.technicals = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
