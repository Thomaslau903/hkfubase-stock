/* v2_portfolio.js - Multi-Currency Portfolio, Day Price/FX Decomposition, Extended Hours Overlay & Risk */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  function openPositionModal(st, existingPos) {
    var pos = existingPos || { symbol: "", shares: 100, avgCost: 0, currency: "CNY", account: "主账户", note: "" };
    var isEdit = Boolean(existingPos);
    WB.App.openModal(isEdit ? ("编辑持仓 · " + pos.symbol) : "新增持仓记录",
      '<form id="wb-form-pos" class="wb-form-grid">' +
        '<div class="wb-form-field">' +
          '<label>Canonical 代码</label>' +
          '<input class="wb-input" name="symbol" required value="' + U.esc(pos.symbol) + '" ' + (isEdit ? "readonly" : 'placeholder="如 SH:600519 / HK:00700 / US:AAPL"') + '>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>交易币种</label>' +
          '<select class="wb-select" name="currency">' +
            ['CNY', 'HKD', 'USD'].map(function (c) {
              return '<option value="' + c + '"' + (pos.currency === c ? " selected" : "") + '>' + c + '</option>';
            }).join("") +
          '</select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>持股数量（股）</label>' +
          '<input class="wb-input wb-num" type="number" step="any" min="0" name="shares" required value="' + U.esc(pos.shares) + '">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>持仓均价（原币）</label>' +
          '<input class="wb-input wb-num" type="number" step="any" min="0" name="avgCost" required value="' + U.esc(pos.avgCost) + '">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>所属账户</label>' +
          '<input class="wb-input" name="account" value="' + U.esc(pos.account || "") + '">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>备注</label>' +
          '<input class="wb-input" name="note" value="' + U.esc(pos.note || "") + '">' +
        '</div>' +
        '<div class="wb-form-field wb-span-2" style="flex-direction:row;justify-content:flex-end;gap:8px;margin-top:6px">' +
          '<button type="button" class="wb-btn" id="wb-pos-cancel">取消</button>' +
          '<button type="submit" class="wb-btn wb-btn-accent">保存持仓</button>' +
        '</div>' +
      '</form>',
      function (bodyEl) {
        var cBtn = bodyEl.querySelector("#wb-pos-cancel");
        if (cBtn) cBtn.addEventListener("click", WB.App.closeModal);
        var form = bodyEl.querySelector("#wb-form-pos");
        if (!form) return;
        form.addEventListener("submit", function (e) {
          e.preventDefault();
          var fd = new FormData(form);
          var pf = JSON.parse(JSON.stringify((st.config && st.config.portfolio) || { schemaVersion: 2, baseCurrency: "CNY", cash: {}, positions: [], transactions: [] }));
          var sym = String(fd.get("symbol") || "").trim();
          var nextPos = {
            symbol: sym,
            shares: Number(fd.get("shares") || 0),
            avgCost: Number(fd.get("avgCost") || 0),
            currency: String(fd.get("currency") || "CNY"),
            account: String(fd.get("account") || ""),
            note: String(fd.get("note") || "")
          };
          pf.positions = (pf.positions || []).filter(function (p) { return p.symbol !== sym; });
          if (nextPos.shares > 0) pf.positions.push(nextPos);
          WB.State.apiPost("/api/config/portfolio", pf).then(function (resp) {
            WB.App.closeModal();
            if (resp && resp.board) {
              st.board = resp.board;
              if (resp.config) st.config = Object.assign({}, st.config, resp.config);
              WB.State.emit("board");
            }
            WB.State.showToast("持仓已保存", "ok");
          }).catch(function (err) {
            WB.State.showToast("保存失败: " + err.message, "err");
          });
        });
      }
    );
  }

  function renderExposureBars(title, entries, theme) {
    var html = '<div class="wb-card"><div class="wb-card-header"><h3 class="wb-card-title">' + U.esc(title) + '</h3></div>';
    if (!entries || entries.length === 0) {
      return html + '<div class="wb-empty">暂无敞口分布</div></div>';
    }
    var palette = WB.Charts.getChartPalette(theme).seriesPalette;
    for (var i = 0; i < entries.length; i++) {
      var item = entries[i];
      var pct = Math.max(0, Math.min(100, U.toNum(item.pct) || 0));
      html +=
        '<div class="wb-bar-row">' +
          '<span class="wb-bar-label" title="' + U.esc(item.label) + '">' + U.esc(item.label) + '</span>' +
          '<div class="wb-bar-track"><div class="wb-bar-fill" style="width:' + pct.toFixed(1) + '%;background:' + palette[i % palette.length] + '"></div></div>' +
          '<span class="wb-bar-val wb-num">' + pct.toFixed(1) + '%</span>' +
        '</div>';
    }
    html += '</div>';
    return html;
  }

  function normalizeExposure(obj) {
    if (!obj) return [];
    if (Array.isArray(obj)) {
      return obj.map(function (x) {
        return { label: x.name || x.label || x.market || x.currency || "—", pct: U.toNum(x.weightPct !== undefined ? x.weightPct : x.pct) || 0 };
      });
    }
    return Object.keys(obj).map(function (k) {
      var v = obj[k];
      var pct = (v && typeof v === "object") ? U.toNum(v.weightPct !== undefined ? v.weightPct : v.pct) : U.toNum(v);
      return { label: k, pct: pct || 0 };
    }).sort(function (a, b) { return b.pct - a.pct; });
  }

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var privacy = ui.privacyMode;

    if (st.runtime.redacted || !board.portfolio) {
      container.innerHTML =
        '<div class="wb-card" style="padding:36px 24px;text-align:center">' +
          '<div style="font-size:16px;font-weight:700;margin-bottom:8px">' +
            (st.runtime.redacted ? "🔒 已脱敏快照模式（持仓隐私已彻底移除）" : "暂无持仓数据") +
          '</div>' +
          '<div class="wb-text-sec">当前快照通过 <code>--redact-portfolio</code> 生成或尚未配置 <code>config/portfolio.json</code>，所有持仓明细与 portfolioOnly 标的均已零残留剔除。</div>' +
        '</div>';
      return;
    }

    var pf = board.portfolio;
    var sum = pf.summary || pf;
    var baseCcy = pf.baseCurrency || sum.baseCurrency || "CNY";
    var totalNav = U.toNum(sum.totalNavBase !== undefined ? sum.totalNavBase : sum.totalAssetsBase);
    var equityVal = U.toNum(sum.equityValueBase !== undefined ? sum.equityValueBase : (sum.totalMarketValueBase !== undefined ? sum.totalMarketValueBase : sum.marketValueBase));
    var cashVal = U.toNum(sum.cashValueBase !== undefined ? sum.cashValueBase : sum.totalCashBase);
    var totalPnl = U.toNum(sum.totalPnlBase !== undefined ? sum.totalPnlBase : sum.unrealizedPnlBase);
    var totalPnlPct = U.toNum(sum.totalPnlPct !== undefined ? sum.totalPnlPct : sum.unrealizedPnlPct);
    var dayPnl = U.toNum(sum.dayPnlBase !== undefined ? sum.dayPnlBase : (sum.dayPnlTotalBase !== undefined ? sum.dayPnlTotalBase : sum.dailyPnlBase));
    var dayPnlPct = U.toNum(sum.dayPnlPct !== undefined ? sum.dayPnlPct : sum.dailyPnlPct);
    if (dayPnlPct === null && dayPnl !== null && totalNav !== null && (totalNav - dayPnl) > 0) {
      dayPnlPct = (dayPnl / (totalNav - dayPnl)) * 100.0;
    }
    var dayPricePnl = U.toNum(sum.dayPricePnlBase !== undefined ? sum.dayPricePnlBase : (sum.dayPnlAssetBase !== undefined ? sum.dayPnlAssetBase : U.getPath(pf, "dailyAttribution.assetPnlBase")));
    var dayFxPnl = U.toNum(sum.dayFxPnlBase !== undefined ? sum.dayFxPnlBase : (sum.dayPnlFxBase !== undefined ? sum.dayPnlFxBase : U.getPath(pf, "dailyAttribution.fxPnlBase")));
    var dayCrossPnl = U.toNum(sum.dayCrossPnlBase !== undefined ? sum.dayCrossPnlBase : (sum.dayPnlCrossBase !== undefined ? sum.dayPnlCrossBase : U.getPath(pf, "dailyAttribution.crossPnlBase")));

    var risk = pf.concentration || pf.risk || {};
    var hhi = U.toNum(risk.hhi);
    var riskWarnings = Array.isArray(risk.warnings) ? risk.warnings : (Array.isArray(pf.riskWarnings) ? pf.riskWarnings : []);

    var extOverlay = pf.extendedHoursOverlay || null;
    var extDelta = extOverlay ? U.toNum(extOverlay.totalDeltaBase !== undefined ? extOverlay.totalDeltaBase : extOverlay.deltaPnlBase) : null;
    var extHasData = Boolean(extOverlay && (extOverlay.hasExtendedData === true || extDelta !== null));
    var positions = Array.isArray(pf.positions) ? pf.positions : (Array.isArray(pf.holdings) ? pf.holdings : []);

    var html =
      '<div class="wb-grid-kpi">' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>组合总净值 (' + U.esc(baseCcy) + ')</span><span class="wb-pill wb-pill-accent">正盘计价</span></div>' +
          '<div class="wb-kpi-value wb-num">' + U.maskMoney(U.esc(U.fmtMoney(totalNav, baseCcy)), privacy) + '</div>' +
          '<div class="wb-kpi-sub">证券 ' + U.maskMoney(U.esc(U.fmtCompact(equityVal, baseCcy)), privacy) + ' · 现金 ' + U.maskMoney(U.esc(U.fmtCompact(cashVal, baseCcy)), privacy) + '</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>当日总盈亏（价差+汇兑）</span></div>' +
          '<div class="wb-kpi-value wb-num ' + U.pctClass(dayPnl, "CN", ui.colorConvention) + '">' + U.maskMoney(U.esc(U.fmtSignedMoney(dayPnl, baseCcy)), privacy) + '</div>' +
          '<div class="wb-kpi-sub">涨跌 ' + U.esc(U.fmtPct(dayPnlPct, 2)) + ' · 股价 ' + U.maskMoney(U.esc(U.fmtSignedMoney(dayPricePnl, baseCcy, 0)), privacy) + ' · 汇兑 ' + U.maskMoney(U.esc(U.fmtSignedMoney(dayFxPnl, baseCcy, 0)), privacy) +
          (dayCrossPnl !== null ? ' · 交叉 ' + U.maskMoney(U.esc(U.fmtSignedMoney(dayCrossPnl, baseCcy, 0)), privacy) : '') + '</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>累计持仓浮盈</span></div>' +
          '<div class="wb-kpi-value wb-num ' + U.pctClass(totalPnl, "CN", ui.colorConvention) + '">' + U.maskMoney(U.esc(U.fmtSignedMoney(totalPnl, baseCcy)), privacy) + '</div>' +
          '<div class="wb-kpi-sub">累计收益率 ' + U.esc(U.fmtPct(totalPnlPct, 2)) + '</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>集中度 HHI 指数</span><span class="wb-pill ' + (riskWarnings.length > 0 ? "wb-pill-amber" : "wb-pill-live") + '">' + (riskWarnings.length > 0 ? riskWarnings.length + ' 项风险提示' : '分散良好') + '</span></div>' +
          '<div class="wb-kpi-value wb-num">' + U.esc(hhi !== null ? Math.round(hhi).toString() : "—") + '</div>' +
          '<div class="wb-kpi-sub">持仓 ' + positions.length + ' 只 · 基准货币 ' + U.esc(baseCcy) + '</div></div>' +
      '</div>';

    // Extended Hours Overlay (Strictly Isolated from Regular P&L)
    if (extHasData && extDelta !== null) {
      var extIndNav = U.toNum(extOverlay.indicativeNavBase !== undefined ? extOverlay.indicativeNavBase : (totalNav !== null ? totalNav + extDelta : null));
      html +=
        '<div class="wb-alert-banner wb-banner-ccy-mismatch" style="margin-bottom:12px">' +
          '<span class="wb-banner-icon">🌙</span>' +
          '<div><strong>美股盘前/盘后参考盈亏叠加层（独立展示，不计入正盘主盈亏）：</strong>' +
            '盘前/盘后变动 ' + U.maskMoney('<strong class="wb-num">' + U.esc(U.fmtSignedMoney(extDelta, baseCcy)) + '</strong>', privacy) +
            (extIndNav !== null ? ' · 参考净值 ' + U.maskMoney('<span class="wb-num">' + U.esc(U.fmtMoney(extIndNav, baseCcy)) + '</span>', privacy) : '') +
            '（仅含活跃扩展盘美股标的）' +
          '</div>' +
        '</div>';
    }

    if (riskWarnings.length > 0) {
      html +=
        '<div class="wb-alert-banner wb-banner-stale" style="margin-bottom:12px">' +
          '<span class="wb-banner-icon">⚠</span>' +
          '<div><strong>仓位集中度风控提醒：</strong>' + riskWarnings.map(function (w) { return U.esc(typeof w === "string" ? w : (w.message || w.code || JSON.stringify(w))); }).join("；") + '</div>' +
        '</div>';
    }

    html +=
      '<div class="wb-grid-3">' +
        renderExposureBars("市场敞口分布", normalizeExposure(pf.marketExposure || U.getPath(pf, "exposure.byMarket")), ui.theme) +
        renderExposureBars("币种敞口分布", normalizeExposure(pf.currencyExposure || U.getPath(pf, "exposure.byCurrency")), ui.theme) +
        renderExposureBars("行业 / 资产敞口", normalizeExposure(pf.sectorExposure || pf.industryExposure || U.getPath(pf, "exposure.byIndustry") || U.getPath(pf, "exposure.bySector")), ui.theme) +
      '</div>';

    html +=
      '<div class="wb-card">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">持仓明细（按基准币种 ' + U.esc(baseCcy) + ' 折算）</h3>' +
          (WB.State.isServerMode() ? '<button id="wb-pos-add" type="button" class="wb-btn wb-btn-accent">+ 新增持仓</button>' : '') +
        '</div>' +
        '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>' +
          '<th class="wb-left wb-sticky-col">标的</th>' +
          '<th>持股数</th>' +
          '<th>成本价</th>' +
          '<th>现价(正盘)</th>' +
          '<th>原币市值</th>' +
          '<th>折算市值(' + U.esc(baseCcy) + ')</th>' +
          '<th>仓位占比</th>' +
          '<th>当日盈亏</th>' +
          '<th>累计浮盈</th>' +
          '<th>累计收益率</th>' +
          '<th class="wb-left">账户 / 备注</th>' +
          (WB.State.isServerMode() ? '<th class="wb-center">操作</th>' : '') +
        '</tr></thead><tbody>';

    if (positions.length === 0) {
      html += '<tr><td colspan="12" class="wb-empty">当前无持仓记录</td></tr>';
    } else {
      for (var i = 0; i < positions.length; i++) {
        var p = positions[i];
        var row = A.getRowBySymbol(board, p.symbol);
        var mkt = p.market || (row && row.market) || "CN";
        var ccy = p.currency || (row && row.currency) || baseCcy;
        var mvNative = U.toNum(p.marketValueNative !== undefined ? p.marketValueNative : p.marketValue);
        var mvBase = U.toNum(p.marketValueBase);
        var weight = U.toNum(p.weightPct !== undefined ? p.weightPct : (p.weightTotalPct !== undefined ? p.weightTotalPct : p.weightEquityPct));
        var pDay = U.toNum(p.dayPnlBase !== undefined ? p.dayPnlBase : (p.dayPnlTotalBase !== undefined ? p.dayPnlTotalBase : p.dailyPnlBase));
        var pTot = U.toNum(p.totalPnlBase !== undefined ? p.totalPnlBase : p.unrealizedPnlBase);
        var pTotPct = U.toNum(p.totalPnlPct !== undefined ? p.totalPnlPct : p.unrealizedPnlPct);

        html +=
          '<tr class="wb-row-click" data-open-drawer="' + U.esc(p.symbol) + '">' +
            '<td class="wb-left wb-sticky-col">' +
              '<div class="wb-sym-cell">' +
                '<div class="wb-sym-top"><span class="wb-pill ' + U.marketBadgeClass(mkt) + '">' + U.esc(U.marketLabel(mkt)) + '</span>' +
                  '<span class="wb-sym-name">' + U.esc(p.name || (row && row.name) || p.symbol) + '</span>' +
                  (row && row.portfolioOnly ? '<span class="wb-pill wb-pill-purple">仅持仓</span>' : '') +
                '</div>' +
                '<div class="wb-sym-code wb-num">' + U.esc(p.symbol) + '</div>' +
              '</div>' +
            '</td>' +
            '<td class="wb-num">' + U.maskMoney(U.esc(U.fmtNum(p.shares, 0)), privacy) + '</td>' +
            '<td class="wb-num">' + U.esc(U.ccySymbol(ccy) + U.fmtNum(p.avgCost, 2)) + '</td>' +
            '<td class="wb-num">' + U.esc(U.ccySymbol(ccy) + U.fmtNum(p.price !== undefined ? p.price : U.getPath(row, "quote.price"), 2)) + '</td>' +
            '<td class="wb-num">' + U.maskMoney(U.esc(U.fmtMoney(mvNative, ccy, 0)), privacy) + '</td>' +
            '<td class="wb-num"><strong>' + U.maskMoney(U.esc(U.fmtMoney(mvBase, baseCcy, 0)), privacy) + '</strong></td>' +
            '<td class="wb-num">' + U.esc(weight !== null ? weight.toFixed(1) + "%" : "—") + '</td>' +
            '<td class="wb-num ' + U.pctClass(pDay, mkt, ui.colorConvention) + '">' + U.maskMoney(U.esc(U.fmtSignedMoney(pDay, baseCcy, 0)), privacy) + '</td>' +
            '<td class="wb-num ' + U.pctClass(pTot, mkt, ui.colorConvention) + '">' + U.maskMoney(U.esc(U.fmtSignedMoney(pTot, baseCcy, 0)), privacy) + '</td>' +
            '<td class="wb-num ' + U.pctClass(pTotPct, mkt, ui.colorConvention) + '"><strong>' + U.esc(U.fmtPct(pTotPct, 2)) + '</strong></td>' +
            '<td class="wb-left"><span class="wb-text-sec">' + U.esc(p.account || "—") + '</span>' + (p.note ? ' · ' + U.esc(p.note) : '') + '</td>' +
            (WB.State.isServerMode()
              ? '<td class="wb-center"><button type="button" class="wb-btn wb-btn-sm" data-edit-pos="' + U.esc(p.symbol) + '">编辑</button></td>'
              : '') +
          '</tr>';
      }
    }

    html += '</tbody></table></div></div>';
    container.innerHTML = html;

    var addBtn = container.querySelector("#wb-pos-add");
    if (addBtn) addBtn.addEventListener("click", function () { openPositionModal(st, null); });

    container.querySelectorAll("[data-edit-pos]").forEach(function (btn) {
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        var sym = btn.getAttribute("data-edit-pos");
        var rawPositions = (st.config && st.config.portfolio && st.config.portfolio.positions) || positions;
        var found = null;
        for (var k = 0; k < rawPositions.length; k++) {
          if (rawPositions[k].symbol === sym) { found = rawPositions[k]; break; }
        }
        openPositionModal(st, found || { symbol: sym });
      });
    });

    container.querySelectorAll("tr[data-open-drawer]").forEach(function (tr) {
      tr.addEventListener("click", function (e) {
        if (e.target && e.target.closest && e.target.closest("button")) return;
        WB.State.setUi({ drawerSymbol: tr.getAttribute("data-open-drawer") }, "drawer");
      });
    });
  }

  WB.Views = WB.Views || {};
  WB.Views.portfolio = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
