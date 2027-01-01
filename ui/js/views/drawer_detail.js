/* drawer_detail.js - Right-Side Panoramic Stock Drawer with 3 Degradation Banners, v2.1 Badges & Mini K-Line */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  function render(st) {
    var backdrop = document.getElementById("wb-drawer-backdrop");
    var drawer = document.getElementById("wb-drawer");
    var content = document.getElementById("wb-drawer-content");
    if (!backdrop || !drawer || !content) return;

    var sym = st.ui.drawerSymbol;
    if (!sym) {
      backdrop.classList.add("wb-hidden");
      drawer.classList.add("wb-hidden");
      return;
    }

    var board = st.board || {};
    var row = A.getRowBySymbol(board, sym);
    if (!row) {
      backdrop.classList.add("wb-hidden");
      drawer.classList.add("wb-hidden");
      return;
    }

    backdrop.classList.remove("wb-hidden");
    drawer.classList.remove("wb-hidden");

    var q = row.quote || {};
    var deg = A.getDegradationFlags(row);
    var lotInfo = U.calcBoardLotCost(row);
    var ext = q.extendedHours;
    var pctCls = U.pctClass(q.pct, row.market, st.ui.colorConvention);
    var ccy = q.currency || row.currency || "";
    var ts = A.getTechSummary(row);
    var em = A.getEtfMeta(row);
    var pi = A.getPeriodInfo(row);
    var anns = (row.announcements && Array.isArray(row.announcements.items)) ? row.announcements.items.slice(0, 6) : [];
    var bars = A.getKlineBars(board, sym);
    var bollProfile = U.getPath(st, "config.settings.bollProfile", "population");

    var bannersHtml = "";
    if (deg.unadjusted) {
      bannersHtml +=
        '<div class="wb-alert-banner wb-banner-unadjusted" style="margin-bottom:8px">' +
          '<span class="wb-banner-icon">⚠</span>' +
          '<div><strong>K线未复权警告 (unadjusted)：</strong>该标的降级为不复权日线，均线、BOLL 与指标可能受历史除权缺口失真影响。</div>' +
        '</div>';
    }
    if (deg.isStale) {
      bannersHtml +=
        '<div class="wb-alert-banner wb-banner-stale" style="margin-bottom:8px">' +
          '<span class="wb-banner-icon">⚠</span>' +
          '<div><strong>离线缓存降级警示 (isStale=true)：</strong>当前展示的是本地缓存数据，并非最新实盘实时行情。</div>' +
        '</div>';
    }
    if (deg.ccyMismatch) {
      bannersHtml +=
        '<div class="wb-alert-banner wb-banner-ccy-mismatch" style="margin-bottom:8px">' +
          '<span class="wb-banner-icon">💱</span>' +
          '<div><strong>财报币种错配提示：</strong>财报币种 <code>' + U.esc(deg.reportCurrency || "?") + '</code> 与交易币种 <code>' + U.esc(deg.quoteCurrency || "?") + '</code> 不同，动态估值已通过实时汇率折算。</div>' +
        '</div>';
    }

    var etfLine = "";
    if (em && (em.iopv !== null || em.premiumDiscountPct !== null || em.navStatusLabel)) {
      var premCls = em.premiumDiscountPct !== null && em.premiumDiscountPct >= 1.0 ? "wb-etf-prem-high"
        : (em.premiumDiscountPct !== null && em.premiumDiscountPct > 0.3 ? "wb-etf-prem-warn"
        : (em.premiumDiscountPct !== null && em.premiumDiscountPct <= -0.3 ? "wb-etf-disc" : ""));
      etfLine = '<span class="wb-etf-tag wb-num ' + premCls + '">' +
        (em.iopv !== null ? ('IOPV ' + U.ccySymbol(ccy) + U.fmtPrice(em.iopv, row.market, "ETF") + ' · ') : '') +
        (em.premiumDiscountPct !== null ? ((em.premiumDiscountPct >= 0 ? '溢价 ' : '折价 ') + U.fmtPct(em.premiumDiscountPct, 2) + ' ') : '') +
        (em.navStatusLabel ? ('[' + U.esc(em.navStatusLabel) + ']') : '') +
      '</span>';
    }

    var html =
      '<div style="display:flex;align-items:flex-start;justify-content:space-between;gap:12px;margin-bottom:12px">' +
        '<div>' +
          '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">' +
            '<span class="wb-pill ' + U.marketBadgeClass(row.market) + '">' + U.esc(U.marketLabel(row.market)) + '</span>' +
            '<h2 style="margin:0;font-size:18px">' + U.esc(row.name || row.symbol) + '</h2>' +
            '<span class="wb-num wb-text-muted">' + U.esc(row.symbol) + '</span>' +
            (row.assetType ? '<span class="wb-pill wb-pill-muted">' + U.esc(row.assetType) + '</span>' : '') +
            (row.industry ? '<span class="wb-pill wb-pill-muted">' + U.esc(row.industry) + '</span>' : '') +
            (pi.periodType ? '<span class="wb-pill wb-pill-accent">财报 ' + U.esc(pi.periodType) + '</span>' : '') +
          '</div>' +
          '<div style="display:flex;align-items:baseline;gap:10px;margin-top:8px;flex-wrap:wrap">' +
            '<span class="wb-num ' + pctCls + '" style="font-size:26px;font-weight:700">' + U.esc(U.ccySymbol(ccy) + U.fmtPrice(q.price, row.market, row.assetType)) + '</span>' +
            '<span class="wb-num ' + pctCls + '" style="font-size:14px;font-weight:600">' + U.esc(U.fmtSigned(q.change, 2) + " (" + U.fmtPct(q.pct, 2) + ")") + '</span>' +
            etfLine +
            (lotInfo ? '<span class="wb-lot-tag wb-num">港股1手(' + lotInfo.boardLot + '股) ≈ ' + U.esc(U.fmtMoney(lotInfo.cost, lotInfo.currency, 0)) + '</span>' : '') +
            (ext && U.isNum(ext.price)
              ? '<span class="wb-ext-tag wb-num">' + (ext.session === "PRE" ? "美股盘前" : "美股盘后") + ' ' + U.esc(U.ccySymbol(ccy) + U.fmtPrice(ext.price, "US", row.assetType)) + ' ' + U.esc(U.fmtPct(ext.pct, 2)) + '</span>'
              : '') +
          '</div>' +
        '</div>' +
        '<div style="display:flex;gap:6px;flex-shrink:0">' +
          '<button type="button" class="wb-btn wb-btn-sm wb-btn-accent" id="wb-dr-go-tech">全屏K线</button>' +
          '<button type="button" class="wb-icon-btn" id="wb-dr-close" aria-label="关闭抽屉">&times;</button>' +
        '</div>' +
      '</div>' +
      bannersHtml +
      '<div class="wb-card" style="margin-bottom:12px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">日K线速览（支持缩放与十字准星）</h3>' +
          '<div class="wb-chip-group">' +
            (ts.isChoppy ? '<span class="wb-pill wb-pill-choppy">[震荡市 CHOPPY · 信号折半]' + (ts.r2 !== null ? (' R²=' + ts.r2.toFixed(2)) : '') + '</span>' : '') +
            '<span class="wb-pill wb-pill-accent">' + U.esc(ts.label) + (ts.score !== null ? " · " + Math.round(ts.score) : "") + '</span>' +
          '</div>' +
        '</div>' +
        '<div id="wb-drawer-kline" class="wb-chart-box wb-chart-mini"></div>' +
      '</div>' +
      '<div class="wb-card" style="margin-bottom:12px">' +
        '<div class="wb-card-header"><h3 class="wb-card-title">盘口、技术与估值全景</h3><span class="wb-text-muted wb-num">' + U.esc(q.quoteTime || "") + '</span></div>' +
        '<div class="wb-ind-grid">' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">今开 / 昨收</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtNum(q.open, 2) + " / " + U.fmtNum(q.prevClose, 2)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">最高 / 最低</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtNum(q.high, 2) + " / " + U.fmtNum(q.low, 2)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">成交额 / 换手</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtCompact(q.amount, ccy) + " / " + U.fmtPct(q.turnover, 2, false)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">总市值</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtCompact(q.totalCap, ccy)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">PE(TTM) / PB</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtNum(A.getFundamentalMetric(row, "peTtm") !== null ? A.getFundamentalMetric(row, "peTtm") : q.peTtm, 1) + " / " + U.fmtNum(A.getFundamentalMetric(row, "pb") !== null ? A.getFundamentalMetric(row, "pb") : q.pb, 2)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">ROE(TTM) / 股息率</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtPct(A.getFundamentalMetric(row, "roeTtmPct"), 1, false) + " / " + U.fmtPct(A.getFundamentalMetric(row, "dividendYieldPct"), 2, false)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">RSI(14) / ADX(14)</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtNum(U.getPath(row, "indicators.rsi.rsi14", U.getPath(row, "indicators.rsi14")), 1) + " / " + U.fmtNum(U.getPath(row, "indicators.dmi.adx14"), 1)) + '</div></div>' +
          '<div class="wb-ind-tile"><div class="wb-ind-name">52周位置 / 回撤</div><div class="wb-ind-val wb-num">' + U.esc(U.fmtPct(U.getPath(row, "indicators.range52w.pos52wPct", U.getPath(row, "indicators.pos52wPct")), 0, false) + " / " + U.fmtPct(U.getPath(row, "indicators.range52w.ddFrom52wHighPct", U.getPath(row, "indicators.ddFrom52wHighPct")), 1)) + '</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="wb-card">' +
        '<div class="wb-card-header"><h3 class="wb-card-title">最新官方公告 (' + anns.length + ')</h3></div>' +
        (anns.length === 0
          ? '<div class="wb-empty">暂无官方公告</div>'
          : anns.map(function (a) {
              var okUrl = typeof a.url === "string" && (a.url.indexOf("https://") === 0 || a.url.indexOf("http://") === 0);
              return '<div class="wb-ann-item"><div style="min-width:0;flex:1">' +
                (okUrl ? '<a class="wb-ann-title" href="' + U.esc(a.url) + '" target="_blank" rel="noopener noreferrer">' + U.esc(a.titleZh || a.title) + '</a>' : '<div class="wb-ann-title">' + U.esc(a.titleZh || a.title) + '</div>') +
                '<div class="wb-ann-meta"><span class="wb-pill wb-pill-muted">' + U.esc(a.category || "OTHER") + '</span><span>' + U.esc(a.formType || "") + '</span></div>' +
              '</div><span class="wb-num wb-text-muted">' + U.esc(a.date || "") + '</span></div>';
            }).join("")) +
      '</div>';

    content.innerHTML = html;

    var miniStage = content.querySelector("#wb-drawer-kline");
    WB.Charts.createKlineChart(miniStage, bars, row.chartSeedState, {
      bollProfile: bollProfile,
      theme: st.ui.theme,
      market: row.market,
      colorConvention: st.ui.colorConvention,
      showMa: true,
      showBoll: false,
      subPane: "VOL",
      initialBars: 65
    });

    var closeBtn = content.querySelector("#wb-dr-close");
    if (closeBtn) closeBtn.addEventListener("click", function () { WB.State.setUi({ drawerSymbol: null }, "drawer"); });
    var goTech = content.querySelector("#wb-dr-go-tech");
    if (goTech) {
      goTech.addEventListener("click", function () {
        WB.State.setUi({ activeTab: "technicals", selectedSymbol: sym, drawerSymbol: null });
      });
    }
  }

  WB.Drawer = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
