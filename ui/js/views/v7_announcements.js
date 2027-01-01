/* v7_announcements.js - CN (CNINFO) / HK (HKEXnews) / US (SEC) Official Announcements Feed */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  var CAT_MAP = {
    ALL: { label: "全部分类", pill: "wb-pill-muted" },
    EARNINGS: { label: "业绩财报", pill: "wb-pill-accent" },
    DIVIDEND_BUYBACK: { label: "分红回购", pill: "wb-pill-green" },
    CORPORATE_ACTION: { label: "公司行动", pill: "wb-pill-amber" },
    OTHER: { label: "其他公告", pill: "wb-pill-muted" }
  };

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var all = A.getAllAnnouncements(board);

    var filtered = all.filter(function (it) {
      if (ui.annCategory !== "ALL" && it.category !== ui.annCategory) return false;
      if (ui.annMarket !== "ALL" && it.market !== ui.annMarket) return false;
      if (ui.annSearch) {
        var q = ui.annSearch.toLowerCase();
        var hay = (it.symbol + " " + it.name + " " + it.title + " " + it.titleZh + " " + it.formType).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });

    var html =
      '<div class="wb-toolbar">' +
        '<div class="wb-chip-group">' +
          Object.keys(CAT_MAP).map(function (c) {
            return '<button type="button" class="wb-chip' + (ui.annCategory === c ? " active" : "") + '" data-ann-cat="' + c + '">' + U.esc(CAT_MAP[c].label) + '</button>';
          }).join("") +
          '<select id="wb-ann-mkt" class="wb-select" style="margin-left:4px">' +
            '<option value="ALL">全部市场</option>' +
            '<option value="CN"' + (ui.annMarket === "CN" ? " selected" : "") + '>A股 (巨潮)</option>' +
            '<option value="HK"' + (ui.annMarket === "HK" ? " selected" : "") + '>港股 (披露易)</option>' +
            '<option value="US"' + (ui.annMarket === "US" ? " selected" : "") + '>美股 (SEC)</option>' +
          '</select>' +
        '</div>' +
        '<input id="wb-ann-search" type="search" class="wb-input" placeholder="检索公告标题 / 关键词 / 代码..." value="' + U.esc(ui.annSearch) + '" style="width:240px">' +
      '</div>';

    html += '<div class="wb-card"><div class="wb-card-header"><h3 class="wb-card-title">三市场官方公告流 (' + filtered.length + ' / ' + all.length + ')</h3><span class="wb-text-muted">零 LLM 本地规则 4 分类 + 美股 SEC 中文摘要</span></div>';

    if (filtered.length === 0) {
      html += '<div class="wb-empty">暂无匹配的官方公告记录</div>';
    } else {
      for (var i = 0; i < filtered.length; i++) {
        var it = filtered[i];
        var catInfo = CAT_MAP[it.category] || CAT_MAP.OTHER;
        var hasSafeUrl = typeof it.url === "string" && (it.url.indexOf("https://") === 0 || it.url.indexOf("http://") === 0);
        var titleBlock = hasSafeUrl
          ? '<a class="wb-ann-title" href="' + U.esc(it.url) + '" target="_blank" rel="noopener noreferrer">' + U.esc(it.titleZh || it.title) + '</a>'
          : '<div class="wb-ann-title">' + U.esc(it.titleZh || it.title) + '</div>';

        html +=
          '<div class="wb-ann-item">' +
            '<div style="min-width:0;flex:1">' +
              titleBlock +
              (it.titleZh && it.title && it.titleZh !== it.title ? '<div class="wb-text-muted" style="font-size:11px;margin-top:2px">' + U.esc(it.title) + '</div>' : '') +
              '<div class="wb-ann-meta">' +
                '<span class="wb-pill ' + U.marketBadgeClass(it.market) + '">' + U.esc(U.marketLabel(it.market)) + '</span>' +
                '<span class="wb-pill ' + catInfo.pill + '">' + U.esc(catInfo.label) + '</span>' +
                '<strong class="wb-num">' + U.esc(it.symbol) + '</strong>' +
                '<span>' + U.esc(it.name) + '</span>' +
                (it.formType ? '<span class="wb-pill wb-pill-muted">' + U.esc(it.formType) + '</span>' : '') +
                (it.source ? '<span>来源: ' + U.esc(it.source) + '</span>' : '') +
              '</div>' +
            '</div>' +
            '<div class="wb-num wb-text-sec" style="flex-shrink:0;text-align:right">' +
              '<div>' + U.esc(it.date || "—") + '</div>' +
              (it.docFormat ? '<div style="font-size:10.5px" class="wb-text-muted">' + U.esc(it.docFormat) + '</div>' : '') +
            '</div>' +
          '</div>';
      }
    }
    html += '</div>';
    container.innerHTML = html;

    container.querySelectorAll("[data-ann-cat]").forEach(function (btn) {
      btn.addEventListener("click", function () { WB.State.setUi({ annCategory: btn.getAttribute("data-ann-cat") }); });
    });
    var mktSel = container.querySelector("#wb-ann-mkt");
    if (mktSel) mktSel.addEventListener("change", function () { WB.State.setUi({ annMarket: mktSel.value }); });
    var sInp = container.querySelector("#wb-ann-search");
    if (sInp) sInp.addEventListener("input", U.debounce(function () { WB.State.setUi({ annSearch: sInp.value }); }, 150));
  }

  WB.Views = WB.Views || {};
  WB.Views.announcements = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
