/* v4_fundamentals.js - Cross-Market Tier-A 28 Fundamental Metrics, PeriodType Guard & ETF IOPV */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  var NEG_TAG_ZH = {
    TURNAROUND: "扭亏",
    TURNED_LOSS: "转亏",
    NARROWED_LOSS: "减亏",
    WIDENED_LOSS: "增亏",
    NEG_BASE: "负基数"
  };

  function fmtGrowthWithTag(row, key, tagKey) {
    var val = A.getFundamentalMetric(row, key);
    var tag = A.getFundamentalMetric(row, tagKey);
    var tagTxt = tag && NEG_TAG_ZH[tag] ? ' <span class="wb-pill wb-pill-amber">' + NEG_TAG_ZH[tag] + '</span>' : "";
    return U.esc(U.fmtPct(val, 1)) + tagTxt;
  }

  function renderEtfOverviewCard(row) {
    var em = A.getEtfMeta(row);
    var ccy = (row.quote && row.quote.currency) || row.currency || "";
    var prem = em ? em.premiumDiscountPct : null;
    var premCls = prem !== null && prem >= 1.0 ? "wb-text-red" : (prem !== null && prem > 0.3 ? "wb-text-orange" : (prem !== null && prem <= -0.3 ? "wb-text-green" : ""));
    return '<div class="wb-ind-grid" style="margin-top:4px">' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">跟踪指数</div><div class="wb-ind-val">' + U.esc((em && em.trackingIndex) || "—") + '</div></div>' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">基金规模 AUM</div><div class="wb-ind-val wb-num">' + U.esc(em && em.aum !== null ? U.fmtCompact(em.aum, ccy) : "—") + '</div></div>' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">参考净值 IOPV</div><div class="wb-ind-val wb-num">' + U.esc(em && em.iopv !== null ? (U.ccySymbol(ccy) + U.fmtPrice(em.iopv, row.market, "ETF")) : "—") + '</div></div>' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">场内折溢价</div><div class="wb-ind-val wb-num ' + premCls + '">' + U.esc(prem !== null ? U.fmtPct(prem, 2) : "—") + (prem !== null && prem > 0.3 ? ' ⚠' : '') + '</div></div>' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">净值口径 (navStatus)</div><div class="wb-ind-val">' + U.esc((em && em.navStatusLabel) || "—") + '</div></div>' +
      '<div class="wb-ind-tile"><div class="wb-ind-name">费率 / 股息率</div><div class="wb-ind-val wb-num">' + U.esc(em && em.expenseRatio !== null ? em.expenseRatio.toFixed(2) + "%" : "—") + ' / ' + U.esc(em && em.dividendYieldTtm !== null ? em.dividendYieldTtm.toFixed(2) + "%" : "—") + '</div></div>' +
    '</div>';
  }

  function renderEtfPremPill(row) {
    var em = A.getEtfMeta(row);
    if (!em) return '<span class="wb-pill wb-pill-muted">ETF</span>';
    var parts = [];
    if (em.iopv !== null) parts.push("IOPV " + U.fmtPrice(em.iopv, row.market, "ETF"));
    if (em.premiumDiscountPct !== null) {
      var p = em.premiumDiscountPct;
      var cls = p >= 1.0 ? "wb-pill-red" : (p > 0.3 ? "wb-pill-orange" : (p <= -0.3 ? "wb-pill-green" : "wb-pill-muted"));
      parts.push('<span class="wb-pill ' + cls + ' wb-num">' + (p >= 0 ? "溢价 " : "折价 ") + U.fmtPct(p, 2) + '</span>');
    }
    if (em.navStatusLabel) {
      parts.push('<span class="wb-pill wb-pill-accent">' + U.esc(em.navStatusLabel) + '</span>');
    }
    return parts.length > 0 ? parts.join(" ") : '<span class="wb-pill wb-pill-muted">ETF</span>';
  }

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var rows = A.getRows(board).filter(function (r) {
      if (!r || r.assetType === "INDEX") return false;
      if (ui.fundMarket !== "ALL" && r.market !== ui.fundMarket) return false;
      return true;
    });

    var selSym = ui.fundSelectedSymbol || (rows[0] && rows[0].symbol);
    var selRow = A.getRowBySymbol(board, selSym) || rows[0] || null;

    var html =
      '<div class="wb-toolbar">' +
        '<div class="wb-chip-group">' +
          ['ALL', 'CN', 'HK', 'US'].map(function (m) {
            return '<button type="button" class="wb-chip' + (ui.fundMarket === m ? " active" : "") + '" data-fmkt="' + m + '">' + (m === "ALL" ? "全部市场" : U.marketLabel(m)) + '</button>';
          }).join("") +
        '</div>' +
        '<div class="wb-chip-group">' +
          '<span class="wb-text-muted">多期财报趋势标的：</span>' +
          '<select id="wb-fund-sym" class="wb-select">' +
            rows.map(function (r) {
              return '<option value="' + U.esc(r.symbol) + '"' + (selRow && r.symbol === selRow.symbol ? " selected" : "") + '>' + U.esc(r.symbol + " · " + (r.name || "")) + '</option>';
            }).join("") +
          '</select>' +
        '</div>' +
      '</div>';

    if (selRow) {
      var deg = A.getDegradationFlags(selRow);
      var fund = selRow.fundamentals || {};
      var pInfo = A.getPeriodInfo(selRow);
      var hist = Array.isArray(fund.history) ? fund.history : [];
      if (deg.ccyMismatch) {
        html +=
          '<div class="wb-alert-banner wb-banner-ccy-mismatch" style="margin-bottom:12px">' +
            '<span class="wb-banner-icon">💱</span>' +
            '<div><strong>财报币种错配提示 (' + U.esc(selRow.symbol) + ')：</strong>财报口径币种为 <code>' + U.esc(deg.reportCurrency || "?") +
            '</code>，行情交易币种为 <code>' + U.esc(deg.quoteCurrency || "?") +
            '</code>；动态估值已自动通过实时汇率折算对齐，财务绝对值保留原报币种。</div>' +
          '</div>';
      }

      html +=
        '<div class="wb-card" style="margin-bottom:14px">' +
          '<div class="wb-card-header">' +
            '<h3 class="wb-card-title">' + U.esc((selRow.name || selRow.symbol) + (selRow.assetType === "ETF" ? " · ETF 净值与折溢价诊断" : (" · 多期财报趋势（" + hist.length + " 期）"))) + '</h3>' +
            '<div class="wb-chip-group">' +
              (pInfo.periodType ? '<span class="wb-pill wb-pill-accent" title="最新报告期 ' + U.esc(pInfo.reportDate || "") + '">报告期: ' + U.esc(pInfo.periodType) + '</span>' : '') +
              '<span class="wb-pill wb-pill-muted">准则: ' + U.esc(fund.accountingStandard || "—") + '</span>' +
              '<span class="wb-pill wb-pill-muted">币种: ' + U.esc(fund.reportCurrency || selRow.currency || "—") + '</span>' +
              (selRow.sectorType && selRow.sectorType !== "NON_FINANCIAL" ? '<span class="wb-pill wb-pill-purple">豁免行业: ' + U.esc(selRow.sectorType) + '</span>' : '') +
              (selRow.assetType === "ETF" ? '<span class="wb-pill wb-pill-amber">ETF 适用 IOPV/折溢价口径</span>' : '') +
            '</div>' +
          '</div>' +
          (selRow.assetType === "ETF"
            ? renderEtfOverviewCard(selRow)
            : (hist.length >= 2
                ? '<div class="wb-canvas-wrap"><canvas id="wb-fund-chart"></canvas></div>'
                : '<div class="wb-empty">多期历史财报不足 2 期</div>')) +
        '</div>';
    }

    html +=
      '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>' +
        '<th class="wb-left wb-sticky-col">标的</th>' +
        '<th class="wb-center">报告期 / 准则 / 币种</th>' +
        '<th>PE(TTM)</th>' +
        '<th>PB</th>' +
        '<th>PS(TTM)</th>' +
        '<th>股息率</th>' +
        '<th>ROE(TTM)</th>' +
        '<th>毛利率</th>' +
        '<th>净利率</th>' +
        '<th>营收同比</th>' +
        '<th>净利同比</th>' +
        '<th>3年营收CAGR</th>' +
        '<th>OCF/净利</th>' +
        '<th>资产负债率 / ETF折溢价</th>' +
      '</tr></thead><tbody>';

    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var f = r.fundamentals || {};
      var degRow = A.getDegradationFlags(r);
      var pi = A.getPeriodInfo(r);
      var isEtf = r.assetType === "ETF";
      var isExempt = isEtf || (r.sectorType && r.sectorType !== "NON_FINANCIAL");
      var periodBadge = pi.periodType
        ? '<span class="wb-pill wb-pill-accent" title="最新报告期: ' + U.esc(pi.reportDate || "—") + '（防异构报告期误比）">' + U.esc(pi.periodType) + '</span> '
        : '';

      html +=
        '<tr class="wb-row-click" data-fund-pick="' + U.esc(r.symbol) + '">' +
          '<td class="wb-left wb-sticky-col">' +
            '<div class="wb-sym-cell">' +
              '<div class="wb-sym-top"><span class="wb-pill ' + U.marketBadgeClass(r.market) + '">' + U.esc(U.marketLabel(r.market)) + '</span><span class="wb-sym-name">' + U.esc(r.name || r.symbol) + '</span></div>' +
              '<div class="wb-sym-code wb-num">' + U.esc(r.symbol) + (isExempt ? ' · ' + U.esc(isEtf ? "ETF" : r.sectorType) : '') + '</div>' +
            '</div>' +
          '</td>' +
          '<td class="wb-center">' +
            (isEtf
              ? '<span class="wb-pill wb-pill-amber">ETF</span> ' + renderEtfPremPill(r)
              : (periodBadge +
                 '<span class="wb-pill wb-pill-muted">' + U.esc(f.accountingStandard || "—") + '</span> ' +
                 '<span class="wb-pill ' + (degRow.ccyMismatch ? "wb-pill-cyan" : "wb-pill-muted") + '">' + U.esc(f.reportCurrency || r.currency || "—") + (degRow.ccyMismatch ? " ⚠" : "") + '</span>')) +
          '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtNum(A.getFundamentalMetric(r, "peTtm"), 1)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtNum(A.getFundamentalMetric(r, "pb"), 2)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtNum(A.getFundamentalMetric(r, "psTtm"), 2)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(r, "dividendYieldPct"), 2, false)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(r, "roeTtmPct"), 1, false)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(r, "grossMarginPct"), 1, false)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(r, "netMarginPct"), 1, false)) + '</td>' +
          '<td class="wb-num">' + fmtGrowthWithTag(r, "revenueYoyPct", "revenueYoyTag") + '</td>' +
          '<td class="wb-num">' + fmtGrowthWithTag(r, "netIncomeYoyPct", "netIncomeYoyTag") + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(r, "revenueCagr3yPct"), 1)) + '</td>' +
          '<td class="wb-num">' + U.esc(U.fmtNum(A.getFundamentalMetric(r, "ocfToNetIncome"), 2)) + '</td>' +
          '<td class="wb-num">' + (isEtf ? renderEtfPremPill(r) : U.esc(U.fmtPct(A.getFundamentalMetric(r, "debtToAssetsPct"), 1, false))) + '</td>' +
        '</tr>';
    }
    html += '</tbody></table></div>';
    container.innerHTML = html;

    var canvas = container.querySelector("#wb-fund-chart");
    if (canvas && selRow && selRow.fundamentals && Array.isArray(selRow.fundamentals.history) && selRow.fundamentals.history.length >= 2) {
      var pal = WB.Charts.getChartPalette(ui.theme).seriesPalette;
      var sortedHist = selRow.fundamentals.history.slice().sort(function (a, b) {
        return String(a.reportDate || a.date || "").localeCompare(String(b.reportDate || b.date || ""));
      });
      var roePts = [], gmPts = [], nmPts = [];
      for (var h = 0; h < sortedHist.length; h++) {
        var it = sortedHist[h];
        var ptTag = it.periodType ? (" " + it.periodType) : "";
        var lbl = String(it.reportDate || it.period || it.date || h).slice(0, 7) + ptTag;
        var rev = U.toNum(it.revenue);
        var gp = U.toNum(it.grossProfit);
        var np = U.toNum(it.netProfit !== undefined ? it.netProfit : it.netIncome);
        var roeV = U.toNum(it.roePct !== undefined ? it.roePct : it.roe);
        var gmV = U.toNum(it.grossMarginPct !== undefined ? it.grossMarginPct : it.grossMargin);
        if (gmV === null && rev !== null && rev > 0 && gp !== null) gmV = (gp / rev) * 100.0;
        var nmV = U.toNum(it.netMarginPct !== undefined ? it.netMarginPct : it.netMargin);
        if (nmV === null && rev !== null && rev > 0 && np !== null) nmV = (np / rev) * 100.0;
        roePts.push({ x: lbl, y: roeV });
        gmPts.push({ x: lbl, y: gmV });
        nmPts.push({ x: lbl, y: nmV });
      }
      WB.Charts.drawMultiLineChart(canvas, [
        { label: "毛利率%", color: pal[0], points: gmPts },
        { label: "净利率%", color: pal[1], points: nmPts },
        { label: "ROE%", color: pal[2], points: roePts }
      ], {
        theme: ui.theme,
        yFormatter: function (v) { return v.toFixed(0) + "%"; }
      });
    }

    container.querySelectorAll("[data-fmkt]").forEach(function (btn) {
      btn.addEventListener("click", function () { WB.State.setUi({ fundMarket: btn.getAttribute("data-fmkt") }); });
    });
    var selEl = container.querySelector("#wb-fund-sym");
    if (selEl) selEl.addEventListener("change", function () { WB.State.setUi({ fundSelectedSymbol: selEl.value }); });
    container.querySelectorAll("tr[data-fund-pick]").forEach(function (tr) {
      tr.addEventListener("click", function () {
        var sym = tr.getAttribute("data-fund-pick");
        WB.State.setUi({ fundSelectedSymbol: sym });
      });
    });
  }

  WB.Views = WB.Views || {};
  WB.Views.fundamentals = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
