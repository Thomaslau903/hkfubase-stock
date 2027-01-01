/* v1_watchlist.js - Watchlist Overview Table, Filters, HK Board Lot, US Extended Hours, ETF IOPV & Modal */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  function renderDegradationChips(row) {
    var f = A.getDegradationFlags(row);
    var out = "";
    if (f.unadjusted) {
      out += '<span class="wb-pill wb-pill-red" title="K线数据源降级为不复权口径">未复权</span> ';
    }
    if (f.isStale) {
      out += '<span class="wb-pill wb-pill-amber" title="当前使用离线本地缓存快照">缓存</span> ';
    }
    if (f.ccyMismatch) {
      out += '<span class="wb-pill wb-pill-cyan" title="财报币种(' + U.esc(f.reportCurrency) + ')与行情币种(' + U.esc(f.quoteCurrency) + ')不一致">币种错配</span>';
    }
    return out;
  }

  function renderEtfMetaSub(row) {
    var em = A.getEtfMeta(row);
    if (!em) return "";
    if (em.iopv === null && em.premiumDiscountPct === null && !em.navStatusLabel) return "";
    var ccy = (row.quote && row.quote.currency) || row.currency || "";
    var prem = em.premiumDiscountPct;
    var tagCls = "wb-etf-tag wb-num";
    var premTxt = "";
    if (prem !== null) {
      if (prem >= 1.0) {
        tagCls += " wb-etf-prem-high";
        premTxt = "溢价 " + U.fmtPct(prem, 2) + " ⚠高溢价";
      } else if (prem > 0.3) {
        tagCls += " wb-etf-prem-warn";
        premTxt = "溢价 " + U.fmtPct(prem, 2);
      } else if (prem <= -0.3) {
        tagCls += " wb-etf-disc";
        premTxt = "折价 " + U.fmtPct(prem, 2);
      } else {
        premTxt = (prem >= 0 ? "溢价 " : "折价 ") + U.fmtPct(prem, 2);
      }
    }
    var parts = [];
    if (em.iopv !== null) parts.push("IOPV " + U.ccySymbol(ccy) + U.fmtPrice(em.iopv, row.market, "ETF"));
    if (premTxt) parts.push(premTxt);
    if (em.navStatusLabel) parts.push("[" + em.navStatusLabel + "]");
    return '<div class="' + tagCls + '" title="ETF 参考净值与场内折溢价（正溢价偏高需警惕回落风险）">' + U.esc(parts.join(" · ")) + '</div>';
  }

  function formatDisplayPrice(row, ui, fxRates) {
    var q = row.quote || {};
    var p = U.toNum(q.price);
    if (p === null) return "—";
    var nativeCcy = q.currency || row.currency || "";
    var targetCcy = ui.displayCurrency || "NATIVE";
    if (targetCcy === "NATIVE" || targetCcy === nativeCcy) {
      return U.ccySymbol(nativeCcy) + U.fmtPrice(p, row.market, row.assetType);
    }
    var conv = U.convertAmount(p, nativeCcy, targetCcy, fxRates);
    return U.ccySymbol(targetCcy) + U.fmtPrice(conv, row.market, row.assetType);
  }

  function formatDisplayCap(row, ui, fxRates) {
    var q = row.quote || {};
    var cap = U.toNum(q.totalCap);
    if (cap === null) return "—";
    var nativeCcy = q.currency || row.currency || "";
    var targetCcy = (ui.displayCurrency && ui.displayCurrency !== "NATIVE") ? ui.displayCurrency : nativeCcy;
    var conv = U.convertAmount(cap, nativeCcy, targetCcy, fxRates);
    return U.fmtCompact(conv, targetCcy);
  }

  function getSortValue(row, key) {
    var q = row.quote || {};
    var ts = A.getTechSummary(row);
    if (key === "symbol") return row.symbol || "";
    if (key === "name") return row.name || "";
    if (key === "price") return U.toNum(q.price);
    if (key === "pct") return U.toNum(q.pct);
    if (key === "amount") return U.toNum(q.amount);
    if (key === "turnover") return U.toNum(q.turnover);
    if (key === "peTtm") return U.toNum(A.getFundamentalMetric(row, "peTtm") !== null ? A.getFundamentalMetric(row, "peTtm") : q.peTtm);
    if (key === "pb") return U.toNum(A.getFundamentalMetric(row, "pb") !== null ? A.getFundamentalMetric(row, "pb") : q.pb);
    if (key === "totalCap") return U.toNum(q.totalCap);
    if (key === "rsi14") return U.toNum(U.getPath(row, "indicators.rsi.rsi14", A.getCoreIndicatorVal(row, "rsi14")));
    if (key === "techScore") return ts.score;
    return row.symbol || "";
  }

  function openAddWatchlistModal(st) {
    var groups = (st.config && st.config.watchlist && st.config.watchlist.groups) || ["核心蓝筹", "港股科技", "美股核心", "全球ETF"];
    var optsHtml = groups.map(function (g) {
      return '<option value="' + U.esc(g) + '">' + U.esc(g) + '</option>';
    }).join("");

    WB.App.openModal("新增自选标的",
      '<form id="wb-form-add-wl" class="wb-form-grid">' +
        '<div class="wb-form-field wb-span-2">' +
          '<label>股票/ETF 代码（支持 SH:600519 / HK:00700 / US:MSFT 或别名 0700.HK / sh600519）</label>' +
          '<input class="wb-input" name="symbol" required placeholder="例如 US:MSFT 或 HK:03690">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>自定义名称（可选，留空自动解析）</label>' +
          '<input class="wb-input" name="name" placeholder="可选">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>所属分组</label>' +
          '<select class="wb-select" name="group">' + optsHtml + '</select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>资产类型</label>' +
          '<select class="wb-select" name="assetType">' +
            '<option value="EQUITY">EQUITY (个股)</option>' +
            '<option value="ETF">ETF</option>' +
            '<option value="ADR">ADR</option>' +
            '<option value="REIT">REIT</option>' +
          '</select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>标签（逗号分隔）</label>' +
          '<input class="wb-input" name="tags" placeholder="例如 AI, 核心资产">' +
        '</div>' +
        '<div class="wb-form-field wb-span-2" style="flex-direction:row;justify-content:flex-end;gap:8px;margin-top:6px">' +
          '<button type="button" class="wb-btn" id="wb-cancel-wl">取消</button>' +
          '<button type="submit" class="wb-btn wb-btn-accent">保存并拉取</button>' +
        '</div>' +
      '</form>',
      function (bodyEl) {
        var cancelBtn = bodyEl.querySelector("#wb-cancel-wl");
        if (cancelBtn) cancelBtn.addEventListener("click", WB.App.closeModal);
        var form = bodyEl.querySelector("#wb-form-add-wl");
        if (!form) return;
        form.addEventListener("submit", function (e) {
          e.preventDefault();
          var fd = new FormData(form);
          var rawSym = String(fd.get("symbol") || "").trim();
          if (!rawSym) return;
          var wl = JSON.parse(JSON.stringify((st.config && st.config.watchlist) || { schemaVersion: 2, groups: groups, benchmarks: [], items: [] }));
          var tags = String(fd.get("tags") || "").split(/[,，]/).map(function (s) { return s.trim(); }).filter(Boolean);
          wl.items = wl.items || [];
          wl.items.push({
            symbol: rawSym,
            name: String(fd.get("name") || "").trim() || rawSym,
            group: String(fd.get("group") || groups[0]),
            assetType: String(fd.get("assetType") || "EQUITY"),
            tags: tags,
            note: ""
          });
          WB.State.apiPost("/api/config/watchlist", wl).then(function (resp) {
            WB.App.closeModal();
            if (resp && resp.board) {
              st.board = resp.board;
              if (resp.config) st.config = Object.assign({}, st.config, resp.config);
              WB.State.emit("board");
            }
            WB.State.showToast("已添加到自选列表", "ok");
          }).catch(function (err) {
            WB.State.showToast("保存失败: " + err.message, "err");
          });
        });
      }
    );
  }

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var rows = A.getRows(board).filter(function (r) { return r && !r.portfolioOnly; });
    var groups = Array.isArray(board.groups) && board.groups.length > 0
      ? board.groups
      : ((st.config && st.config.watchlist && st.config.watchlist.groups) || []);

    var upCount = 0, downCount = 0, flatCount = 0, etfCount = 0, extCount = 0, premWarnCount = 0;
    for (var i = 0; i < rows.length; i++) {
      var pct = U.toNum(U.getPath(rows[i], "quote.pct"));
      if (pct !== null) {
        if (pct > 0) upCount++;
        else if (pct < 0) downCount++;
        else flatCount++;
      }
      if (rows[i].assetType === "ETF") {
        etfCount++;
        var em = A.getEtfMeta(rows[i]);
        if (em && em.premiumDiscountPct !== null && em.premiumDiscountPct > 0.3) premWarnCount++;
      }
      if (U.getPath(rows[i], "quote.extendedHours")) extCount++;
    }

    var filtered = rows.filter(function (r) {
      if (ui.wlMarket !== "ALL") {
        if (ui.wlMarket === "ETF") { if (r.assetType !== "ETF") return false; }
        else if (ui.wlMarket === "ADR") { if (r.assetType !== "ADR" && !r.isADR) return false; }
        else if (r.market !== ui.wlMarket) return false;
      }
      if (ui.wlGroup !== "ALL" && r.group !== ui.wlGroup) return false;
      if (ui.wlSearch) {
        var q = ui.wlSearch.toLowerCase();
        var hay = (r.symbol + " " + (r.name || "") + " " + (r.industry || "") + " " + (r.tags || []).join(" ")).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });

    filtered.sort(function (a, b) {
      var va = getSortValue(a, ui.wlSortKey);
      var vb = getSortValue(b, ui.wlSortKey);
      var dir = ui.wlSortDir === "desc" ? -1 : 1;
      if (va === null && vb === null) return 0;
      if (va === null) return 1;
      if (vb === null) return -1;
      if (typeof va === "string" && typeof vb === "string") return va.localeCompare(vb) * dir;
      return (va - vb) * dir;
    });

    var mktChips = [
      { id: "ALL", label: "全部 (" + rows.length + ")" },
      { id: "CN", label: "A股" },
      { id: "HK", label: "港股" },
      { id: "US", label: "美股" },
      { id: "ETF", label: "ETF (" + etfCount + ")" },
      { id: "ADR", label: "ADR" }
    ];

    var cols = [
      { key: "symbol", label: "标的 / 代码", cls: "wb-left wb-sticky-col" },
      { key: "price", label: "最新价 / IOPV", cls: "" },
      { key: "pct", label: "涨跌幅", cls: "" },
      { key: "amount", label: "成交额", cls: "" },
      { key: "turnover", label: "换手率", cls: "" },
      { key: "peTtm", label: "PE(TTM)", cls: "" },
      { key: "pb", label: "PB", cls: "" },
      { key: "totalCap", label: "总市值", cls: "" },
      { key: "rsi14", label: "RSI(14)", cls: "" },
      { key: "techScore", label: "技术共振", cls: "wb-center" }
    ];

    var html =
      '<div class="wb-grid-kpi">' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>自选标的数</span><span class="wb-pill wb-pill-accent">CN/HK/US</span></div>' +
          '<div class="wb-kpi-value wb-num">' + rows.length + '</div>' +
          '<div class="wb-kpi-sub">含 ' + etfCount + ' 只 ETF' + (premWarnCount > 0 ? (' · <span class="wb-text-orange">' + premWarnCount + '只溢价提醒</span>') : ' · 点击任意行展开全景抽屉') + '</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>涨跌家数分布</span></div>' +
          '<div class="wb-kpi-value wb-num">' + upCount + ' 涨 / ' + downCount + ' 跌</div>' +
          '<div class="wb-kpi-sub">平盘 ' + flatCount + ' · 展示口径 ' + U.esc(ui.displayCurrency) + '</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>美股盘前/盘后报价</span><span class="wb-pill wb-pill-purple">独立副标签</span></div>' +
          '<div class="wb-kpi-value wb-num">' + extCount + ' 只活跃</div>' +
          '<div class="wb-kpi-sub">仅展示不混入正盘持仓主盈亏</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>数据健康度</span></div>' +
          '<div class="wb-kpi-value wb-num">' + U.esc(String(U.getPath(board, "meta.health.quoteOk", rows.length))) + ' / ' + U.esc(String(U.getPath(board, "meta.health.totalSymbols", rows.length))) + '</div>' +
          '<div class="wb-kpi-sub">更新于 ' + U.esc(U.getPath(board, "meta.generatedAtLocal", "—")) + '</div></div>' +
      '</div>';

    html +=
      '<div class="wb-toolbar">' +
        '<div class="wb-chip-group">' +
          mktChips.map(function (c) {
            return '<button type="button" class="wb-chip' + (ui.wlMarket === c.id ? " active" : "") + '" data-wl-mkt="' + c.id + '">' + U.esc(c.label) + '</button>';
          }).join("") +
          '<select id="wb-wl-group" class="wb-select" style="margin-left:4px">' +
            '<option value="ALL">全部分组</option>' +
            groups.map(function (g) {
              return '<option value="' + U.esc(g) + '"' + (ui.wlGroup === g ? " selected" : "") + '>' + U.esc(g) + '</option>';
            }).join("") +
          '</select>' +
        '</div>' +
        '<div class="wb-chip-group">' +
          '<input id="wb-wl-search" type="search" class="wb-input" placeholder="搜索代码 / 名称 / 行业 / 标签 (快捷键 /)" value="' + U.esc(ui.wlSearch) + '" style="width:240px">' +
          (WB.State.isServerMode() ? '<button id="wb-wl-add-btn" type="button" class="wb-btn wb-btn-accent">+ 新增自选</button>' : '') +
        '</div>' +
      '</div>';

    html += '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>';
    for (var ci = 0; ci < cols.length; ci++) {
      var col = cols[ci];
      var arrow = ui.wlSortKey === col.key ? (ui.wlSortDir === "asc" ? " ▲" : " ▼") : "";
      html += '<th class="sortable ' + col.cls + '" data-sort="' + col.key + '">' + U.esc(col.label) + arrow + '</th>';
    }
    html += '<th class="wb-left">质量 / 状态</th>';
    if (WB.State.isServerMode()) html += '<th class="wb-center">操作</th>';
    html += '</tr></thead><tbody>';

    if (filtered.length === 0) {
      html += '<tr><td colspan="' + (cols.length + (WB.State.isServerMode() ? 2 : 1)) + '" class="wb-empty">无匹配标的，请调整筛选条件</td></tr>';
    } else {
      for (var ri = 0; ri < filtered.length; ri++) {
        var r = filtered[ri];
        var q = r.quote || {};
        var pctCls = U.pctClass(q.pct, r.market, ui.colorConvention);
        var lotInfo = U.calcBoardLotCost(r);
        var ext = q.extendedHours;
        var peVal = A.getFundamentalMetric(r, "peTtm");
        if (peVal === null) peVal = U.toNum(q.peTtm);
        var pbVal = A.getFundamentalMetric(r, "pb");
        if (pbVal === null) pbVal = U.toNum(q.pb);
        var rsi14 = U.toNum(U.getPath(r, "indicators.rsi.rsi14", A.getCoreIndicatorVal(r, "rsi14")));
        var ts = A.getTechSummary(r);
        var tsBadge = ts.score !== null
          ? '<span class="wb-pill ' + (ts.score >= 65 ? "wb-pill-green" : (ts.score <= 35 ? "wb-pill-red" : "wb-pill-muted")) + '">' + U.esc(ts.label) + ' ' + Math.round(ts.score) + '</span>'
          : '<span class="wb-pill wb-pill-muted">' + U.esc(ts.label) + '</span>';
        if (ts.isChoppy) {
          tsBadge += '<div style="margin-top:2px"><span class="wb-pill wb-pill-choppy" title="趋势拟合 R²=' + (ts.r2 !== null ? ts.r2.toFixed(2) : "—") + ' · 震荡市信号折半">震荡 CHOPPY</span></div>';
        }

        var priceSub = "";
        if (r.assetType === "ETF") {
          priceSub += renderEtfMetaSub(r);
        }
        if (ext && U.isNum(ext.price)) {
          var extCls = U.pctClass(ext.pct, "US", ui.colorConvention);
          var sessTxt = ext.session === "PRE" ? "盘前" : "盘后";
          priceSub += '<div class="wb-ext-tag wb-num">' + sessTxt + ' ' + U.ccySymbol(q.currency || "USD") + U.fmtPrice(ext.price, "US", r.assetType) +
            ' <span class="' + extCls + '">' + U.fmtPct(ext.pct, 2) + '</span></div>';
        }
        if (lotInfo) {
          priceSub += '<div class="wb-lot-tag wb-num">1手(' + lotInfo.boardLot + '股)≈' + U.fmtMoney(lotInfo.cost, lotInfo.currency, 0) + '</div>';
        }

        html +=
          '<tr class="wb-row-click" data-open-drawer="' + U.esc(r.symbol) + '">' +
            '<td class="wb-left wb-sticky-col">' +
              '<div class="wb-sym-cell">' +
                '<div class="wb-sym-top">' +
                  '<span class="wb-pill ' + U.marketBadgeClass(r.market) + '">' + U.esc(U.marketLabel(r.market)) + '</span>' +
                  '<span class="wb-sym-name" title="' + U.esc(r.name) + '">' + U.esc(r.name || r.symbol) + '</span>' +
                  (r.assetType && r.assetType !== "EQUITY" ? '<span class="wb-pill wb-pill-muted">' + U.esc(r.assetType) + '</span>' : '') +
                '</div>' +
                '<div class="wb-sym-code wb-num">' + U.esc(r.symbol) + (r.industry ? ' · ' + U.esc(r.industry) : '') + '</div>' +
              '</div>' +
            '</td>' +
            '<td class="wb-num"><div><strong>' + U.esc(formatDisplayPrice(r, ui, board.fxRates)) + '</strong></div>' + priceSub + '</td>' +
            '<td class="wb-num ' + pctCls + '"><div><strong>' + U.esc(U.fmtPct(q.pct, 2)) + '</strong></div><div style="font-size:11px">' + U.esc(U.fmtSigned(q.change, 2)) + '</div></td>' +
            '<td class="wb-num">' + U.esc(U.fmtCompact(q.amount, q.currency || r.currency)) + '</td>' +
            '<td class="wb-num">' + U.esc(q.turnover !== null && q.turnover !== undefined ? U.fmtPct(q.turnover, 2, false) : "—") + '</td>' +
            '<td class="wb-num">' + U.esc(peVal !== null ? U.fmtNum(peVal, 1) + "x" : "—") + '</td>' +
            '<td class="wb-num">' + U.esc(pbVal !== null ? U.fmtNum(pbVal, 2) + "x" : "—") + '</td>' +
            '<td class="wb-num">' + U.esc(formatDisplayCap(r, ui, board.fxRates)) + '</td>' +
            '<td class="wb-num ' + (rsi14 !== null && rsi14 >= 70 ? "wb-text-red" : (rsi14 !== null && rsi14 <= 30 ? "wb-text-green" : "")) + '">' + U.esc(U.fmtNum(rsi14, 1)) + '</td>' +
            '<td class="wb-center">' + tsBadge + '</td>' +
            '<td class="wb-left">' + (renderDegradationChips(r) || '<span class="wb-pill wb-pill-live">正常</span>') + '</td>' +
            (WB.State.isServerMode()
              ? '<td class="wb-center"><button type="button" class="wb-btn wb-btn-sm wb-btn-danger" data-del-wl="' + U.esc(r.symbol) + '">移除</button></td>'
              : '') +
          '</tr>';
      }
    }

    html += '</tbody></table></div>';
    container.innerHTML = html;

    container.querySelectorAll("[data-wl-mkt]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        WB.State.setUi({ wlMarket: btn.getAttribute("data-wl-mkt") });
      });
    });

    var grpSel = container.querySelector("#wb-wl-group");
    if (grpSel) {
      grpSel.addEventListener("change", function () {
        WB.State.setUi({ wlGroup: grpSel.value });
      });
    }

    var searchInp = container.querySelector("#wb-wl-search");
    if (searchInp) {
      searchInp.addEventListener("input", U.debounce(function () {
        WB.State.setUi({ wlSearch: searchInp.value });
      }, 150));
    }

    var addBtn = container.querySelector("#wb-wl-add-btn");
    if (addBtn) {
      addBtn.addEventListener("click", function () { openAddWatchlistModal(st); });
    }

    container.querySelectorAll("th[data-sort]").forEach(function (th) {
      th.addEventListener("click", function () {
        var key = th.getAttribute("data-sort");
        var nextDir = (ui.wlSortKey === key && ui.wlSortDir === "desc") ? "asc" : "desc";
        WB.State.setUi({ wlSortKey: key, wlSortDir: nextDir });
      });
    });

    container.querySelectorAll("tr[data-open-drawer]").forEach(function (tr) {
      tr.addEventListener("click", function (e) {
        if (e.target && e.target.closest && e.target.closest("button")) return;
        var sym = tr.getAttribute("data-open-drawer");
        WB.State.setUi({ drawerSymbol: sym, selectedSymbol: sym }, "drawer");
      });
    });

    container.querySelectorAll("[data-del-wl]").forEach(function (btn) {
      btn.addEventListener("click", function (e) {
        e.stopPropagation();
        var sym = btn.getAttribute("data-del-wl");
        var wl = JSON.parse(JSON.stringify((st.config && st.config.watchlist) || { schemaVersion: 2, items: [] }));
        wl.items = (wl.items || []).filter(function (it) { return it.symbol !== sym; });
        WB.State.apiPost("/api/config/watchlist", wl).then(function (resp) {
          if (resp && resp.board) {
            st.board = resp.board;
            if (resp.config) st.config = Object.assign({}, st.config, resp.config);
            WB.State.emit("board");
          }
          WB.State.showToast("已移除 " + sym, "ok");
        }).catch(function (err) {
          WB.State.showToast("移除失败: " + err.message, "err");
        });
      });
    });
  }

  WB.Views = WB.Views || {};
  WB.Views.watchlist = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
