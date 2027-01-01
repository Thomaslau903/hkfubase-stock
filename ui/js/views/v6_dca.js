/* v6_dca.js - Multi-Market Smart DCA Backtest Lab (Regular / MA250 Deviation / Drawdown / Lump-Sum) */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var rows = A.getRows(board);
    var candidates = (board.dca && Array.isArray(board.dca.candidates) && board.dca.candidates.length > 0)
      ? board.dca.candidates.slice()
      : [];
    for (var i = 0; i < rows.length; i++) {
      if (candidates.indexOf(rows[i].symbol) < 0) candidates.push(rows[i].symbol);
    }

    var sym = ui.dcaSymbol || candidates[0] || "SH:510300";
    var row = A.getRowBySymbol(board, sym);
    var ccy = (row && (row.currency || U.getPath(row, "quote.currency"))) || (sym.indexOf("HK:") === 0 ? "HKD" : (sym.indexOf("US:") === 0 ? "USD" : "CNY"));
    var series = (ui.dcaExtraSeries && ui.dcaExtraSeries[sym]) || A.getDcaSeries(board, sym);

    var baseParams = {
      amount: Number(ui.dcaAmount) || 2000,
      frequency: ui.dcaFrequency || "monthly",
      years: Number(ui.dcaYears) || 5,
      feeRate: Number(ui.dcaFeeRate) || 0.001
    };

    var resFixed = WB.DcaEngine.runDcaBacktest(series, Object.assign({}, baseParams, { strategy: "fixed_dca" }));
    var resMa = WB.DcaEngine.runDcaBacktest(series, Object.assign({}, baseParams, { strategy: "ma_deviation" }));
    var resDd = WB.DcaEngine.runDcaBacktest(series, Object.assign({}, baseParams, { strategy: "drawdown" }));
    var lumpAmount = resFixed ? resFixed.totalInvested : (baseParams.amount * 12 * baseParams.years);
    var resLump = WB.DcaEngine.runLumpSum(series, lumpAmount, baseParams.years, baseParams.feeRate);

    var pal = WB.Charts.getChartPalette(ui.theme).seriesPalette;
    var strats = [
      { key: "fixed_dca", label: "普通定投 (1.0x)", color: pal[0], res: resFixed },
      { key: "ma_deviation", label: "均线偏离加码 (MA250)", color: pal[1], res: resMa },
      { key: "drawdown", label: "高点回撤加码 (Peak250)", color: pal[2], res: resDd },
      { key: "lump_sum", label: "期初一次性投入 (同本金)", color: pal[3], res: resLump }
    ];

    var html =
      '<div class="wb-card" style="margin-bottom:14px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">多市场智能定投回测实验室（UTC 整数天 · 防前视 t-1 信号 · XIRR / TWRR / 双口径最大回撤）</h3>' +
          (WB.State.isServerMode()
            ? '<button type="button" class="wb-btn wb-btn-sm wb-btn-accent" id="wb-dca-fetch10y">按需拉取10年完整K线</button>'
            : '<span class="wb-pill wb-pill-muted">当前样本 ' + series.length + ' 根日线</span>') +
        '</div>' +
        '<div class="wb-toolbar" style="margin-bottom:0">' +
          '<div class="wb-chip-group">' +
            '<label class="wb-text-sec">标的:</label>' +
            '<select id="wb-dca-sym" class="wb-select">' +
              candidates.map(function (c) {
                var rObj = A.getRowBySymbol(board, c);
                return '<option value="' + U.esc(c) + '"' + (c === sym ? " selected" : "") + '>' + U.esc(c + (rObj ? " · " + rObj.name : "")) + '</option>';
              }).join("") +
            '</select>' +
            '<label class="wb-text-sec">每期基准(' + U.esc(ccy) + '):</label>' +
            '<input id="wb-dca-amt" type="number" class="wb-input wb-num" min="100" step="100" value="' + baseParams.amount + '" style="width:105px">' +
            '<label class="wb-text-sec">频率:</label>' +
            '<select id="wb-dca-freq" class="wb-select">' +
              '<option value="monthly"' + (baseParams.frequency === "monthly" ? " selected" : "") + '>按月 (monthly)</option>' +
              '<option value="biweekly"' + (baseParams.frequency === "biweekly" ? " selected" : "") + '>双周 (biweekly)</option>' +
              '<option value="weekly"' + (baseParams.frequency === "weekly" ? " selected" : "") + '>按周 (weekly)</option>' +
            '</select>' +
            '<label class="wb-text-sec">回看年限:</label>' +
            '<select id="wb-dca-yrs" class="wb-select">' +
              [1, 2, 3, 5, 8, 10].map(function (y) {
                return '<option value="' + y + '"' + (baseParams.years === y ? " selected" : "") + '>' + y + ' 年</option>';
              }).join("") +
            '</select>' +
            '<label class="wb-text-sec">费率:</label>' +
            '<input id="wb-dca-fee" type="number" class="wb-input wb-num" min="0" max="0.05" step="0.0001" value="' + baseParams.feeRate + '" style="width:82px">' +
          '</div>' +
        '</div>' +
      '</div>';

    if (!resFixed) {
      html += '<div class="wb-card"><div class="wb-empty">当前标的缺少可用于定投回测的历史日线数据</div></div>';
      container.innerHTML = html;
    } else {
      html +=
        '<div class="wb-card" style="margin-bottom:14px">' +
          '<div class="wb-card-header">' +
            '<h3 class="wb-card-title">四策略核心绩效对比（' + U.esc(resFixed.startDate + " ~ " + resFixed.endDate) + '）</h3>' +
            '<span class="wb-text-muted">MA250阶梯: ≤-20%:2.0x / ≤-10%:1.5x / ≤0%:1.2x / ≤10%:1.0x / ≤20%:0.7x / &gt;20%:0.4x</span>' +
          '</div>' +
          '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>' +
            '<th class="wb-left">策略</th>' +
            '<th>期数</th>' +
            '<th>累计投入</th>' +
            '<th>期末市值</th>' +
            '<th>绝对收益</th>' +
            '<th>总收益率</th>' +
            '<th>年化 XIRR</th>' +
            '<th>时间加权 TWRR</th>' +
            '<th>最大回撤(TWRR)</th>' +
            '<th>最大回撤(账户)</th>' +
            '<th>Sharpe</th>' +
            '<th>Calmar</th>' +
          '</tr></thead><tbody>' +
          strats.map(function (s) {
            var r = s.res;
            if (!r) return "";
            var cls = U.pctClass(r.returnPct, row ? row.market : "CN", ui.colorConvention);
            return '<tr>' +
              '<td class="wb-left"><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:' + s.color + ';margin-right:6px"></span><strong>' + U.esc(s.label) + '</strong></td>' +
              '<td class="wb-num">' + r.contributionsCount + '</td>' +
              '<td class="wb-num">' + U.esc(U.fmtMoney(r.totalInvested, ccy, 0)) + '</td>' +
              '<td class="wb-num"><strong>' + U.esc(U.fmtMoney(r.finalValue, ccy, 0)) + '</strong></td>' +
              '<td class="wb-num ' + cls + '">' + U.esc(U.fmtSignedMoney(r.profit, ccy, 0)) + '</td>' +
              '<td class="wb-num ' + cls + '"><strong>' + U.esc(U.fmtPct(r.returnPct, 2)) + '</strong></td>' +
              '<td class="wb-num ' + U.pctClass(r.xirrPct, row ? row.market : "CN", ui.colorConvention) + '"><strong>' + U.esc(U.fmtPct(r.xirrPct, 2)) + '</strong></td>' +
              '<td class="wb-num">' + U.esc(U.fmtPct(r.twrrPct, 2)) + '</td>' +
              '<td class="wb-num wb-text-amber">' + U.esc(U.fmtPct(r.maxDD_TWRR, 2)) + '</td>' +
              '<td class="wb-num wb-text-amber">' + U.esc(U.fmtPct(r.maxDD_Account, 2)) + '</td>' +
              '<td class="wb-num">' + U.esc(U.fmtNum(r.sharpe, 2)) + '</td>' +
              '<td class="wb-num">' + U.esc(U.fmtNum(r.calmar, 2)) + '</td>' +
            '</tr>';
          }).join("") +
          '</tbody></table></div>' +
        '</div>' +
        '<div class="wb-card">' +
          '<div class="wb-card-header"><h3 class="wb-card-title">累计收益率曲线对比 (%)</h3></div>' +
          '<div class="wb-canvas-wrap" style="height:290px"><canvas id="wb-dca-chart"></canvas></div>' +
        '</div>';

      container.innerHTML = html;

      var canvas = container.querySelector("#wb-dca-chart");
      if (canvas) {
        var chartSeries = strats.filter(function (s) { return s.res && s.res.curve; }).map(function (s) {
          var step = Math.max(1, Math.floor(s.res.curve.length / 260));
          var pts = [];
          for (var c = 0; c < s.res.curve.length; c += step) {
            pts.push({ x: s.res.curve[c].date, y: s.res.curve[c].returnPct });
          }
          var lastPt = s.res.curve[s.res.curve.length - 1];
          if (pts.length === 0 || pts[pts.length - 1].x !== lastPt.date) {
            pts.push({ x: lastPt.date, y: lastPt.returnPct });
          }
          return { label: s.label, color: s.color, points: pts, dashed: s.key === "lump_sum" };
        });
        WB.Charts.drawMultiLineChart(canvas, chartSeries, {
          theme: ui.theme,
          yFormatter: function (v) { return v.toFixed(0) + "%"; }
        });
      }
    }

    var bindVal = function (id, key, isNum) {
      var el = container.querySelector(id);
      if (!el) return;
      el.addEventListener("change", function () {
        var patch = {};
        patch[key] = isNum ? Number(el.value) : el.value;
        WB.State.setUi(patch);
      });
    };
    bindVal("#wb-dca-sym", "dcaSymbol", false);
    bindVal("#wb-dca-amt", "dcaAmount", true);
    bindVal("#wb-dca-freq", "dcaFrequency", false);
    bindVal("#wb-dca-yrs", "dcaYears", true);
    bindVal("#wb-dca-fee", "dcaFeeRate", true);

    var fetchBtn = container.querySelector("#wb-dca-fetch10y");
    if (fetchBtn) {
      fetchBtn.addEventListener("click", function () {
        fetchBtn.disabled = true;
        fetchBtn.textContent = "拉取中...";
        WB.State.apiGet("/api/kline?symbol=" + encodeURIComponent(sym) + "&years=10").then(function (data) {
          var bars = (data && (data.bars || data.klines)) || [];
          if (bars.length > 0) {
            var nextExtra = Object.assign({}, ui.dcaExtraSeries);
            nextExtra[sym] = bars.map(function (b) { return { date: b.date, close: b.close }; });
            WB.State.setUi({ dcaExtraSeries: nextExtra });
            WB.State.showToast("已载入 " + sym + " " + bars.length + " 根历史日线", "ok");
          } else {
            WB.State.showToast("未获取到额外历史日线", "warn");
          }
        }).catch(function (err) {
          WB.State.showToast("拉取失败: " + err.message, "err");
        });
      });
    }
  }

  WB.Views = WB.Views || {};
  WB.Views.dca = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
