/* 99_app.js - LuCI Light Sidebar Shell, Two-Tier Topbar, Benchmarks, Global Banners & Router */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  var ICONS = {
    watchlist: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"></rect><rect x="14" y="3" width="7" height="7" rx="1"></rect><rect x="3" y="14" width="7" height="7" rx="1"></rect><rect x="14" y="14" width="7" height="7" rx="1"></rect></svg>',
    portfolio: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"></path><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"></path><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"></path></svg>',
    alerts: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"></path><path d="M13.73 21a2 2 0 0 1-3.46 0"></path></svg>',
    technicals: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="6" y1="4" x2="6" y2="20"></line><rect x="4" y="8" width="4" height="7" rx="0.5"></rect><line x1="12" y1="2" x2="12" y2="18"></line><rect x="10" y="6" width="4" height="6" rx="0.5"></rect><line x1="18" y1="6" x2="18" y2="22"></line><rect x="16" y="10" width="4" height="7" rx="0.5"></rect></svg>',
    fundamentals: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line></svg>',
    factors: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 21 7 21 17 12 22 3 17 3 7 12 2"></polygon><line x1="12" y1="2" x2="12" y2="22"></line><line x1="3" y1="7" x2="21" y2="17"></line><line x1="21" y1="7" x2="3" y2="17"></line></svg>',
    dca: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"></polyline><polyline points="16 7 22 7 22 13"></polyline></svg>',
    announcements: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-2 2Zm0 0a2 2 0 0 1-2-2v-9c0-1.1.9-2 2-2h2"></path><path d="M18 14h-8"></path><path d="M15 18h-5"></path><path d="M10 6h8v4h-8V6Z"></path></svg>',
    radar: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19.07 4.93A10 10 0 0 0 6.99 3.34"></path><path d="M4 6h.01"></path><path d="M2.29 9.62A10 10 0 1 0 21.31 8.35"></path><path d="M16.24 7.76A6 6 0 1 0 8.23 16.67"></path><path d="M12 18h.01"></path><path d="M17.99 11.66A6 6 0 0 1 15.77 16.67"></path><circle cx="12" cy="12" r="2"></circle><path d="m13.41 10.59 5.66-5.66"></path></svg>'
  };

  var NAV_GROUPS = [
    {
      id: "status",
      title: "状态监控",
      en: "Status",
      items: [
        { id: "watchlist", label: "自选总览", keyNum: 1 },
        { id: "portfolio", label: "持仓组合", keyNum: 2 },
        { id: "alerts", label: "预警中心", keyNum: 3 }
      ]
    },
    {
      id: "analytics",
      title: "量化投研",
      en: "Analytics",
      items: [
        { id: "technicals", label: "技术面与 K 线", keyNum: 4 },
        { id: "fundamentals", label: "跨市场基本面", keyNum: 5 },
        { id: "factors", label: "因子与相关性", keyNum: 6 }
      ]
    },
    {
      id: "tools",
      title: "工具与情报",
      en: "Tools & Intel",
      items: [
        { id: "dca", label: "智能 ETF 定投", keyNum: 7 },
        { id: "announcements", label: "官方公告流", keyNum: 8 },
        { id: "radar", label: "信息雷达 (X)", keyNum: 9 }
      ]
    }
  ];

  var FLAT_TABS = [];
  NAV_GROUPS.forEach(function (g) {
    g.items.forEach(function (it) {
      FLAT_TABS.push({ id: it.id, label: it.label, groupTitle: g.title, groupEn: g.en });
    });
  });

  var COLOR_MODES = [
    { id: "market_adaptive", label: "随市场红绿" },
    { id: "cn_red_up", label: "全红涨绿跌" },
    { id: "us_green_up", label: "全绿涨红跌" }
  ];

  function openModal(title, bodyHtml, onMount) {
    var bd = document.getElementById("wb-modal-backdrop");
    var ttl = document.getElementById("wb-modal-title");
    var body = document.getElementById("wb-modal-body");
    if (!bd || !ttl || !body) return;
    ttl.textContent = title || "";
    body.innerHTML = bodyHtml || "";
    bd.classList.remove("wb-hidden");
    if (typeof onMount === "function") onMount(body);
  }

  function closeModal() {
    var bd = document.getElementById("wb-modal-backdrop");
    if (bd) bd.classList.add("wb-hidden");
  }

  function setSidebarOpen(open) {
    var sb = document.getElementById("wb-sidebar");
    var bd = document.getElementById("wb-sidebar-backdrop");
    if (sb) sb.classList.toggle("open", Boolean(open));
    if (bd) bd.classList.toggle("wb-hidden", !open);
  }

  function renderSidebar(st) {
    var nav = document.getElementById("wb-sidebar-nav");
    if (!nav) return;

    var board = st.board || {};
    var wlRows = A.getRows(board).filter(function (r) { return r && !r.portfolioOnly; });
    var posCount = U.getPath(board, "portfolio.positions.length", 0);
    var activeAlertsCount = U.getPath(board, "alerts.activeAlerts.length", 0);
    var annCount = A.getAllAnnouncements(board).length;
    var radar12hCount = U.getPath(board, "radar.brief12h.count12h", 0) || U.getPath(board, "radar.items.length", 0);

    var html = NAV_GROUPS.map(function (grp) {
      var itemsHtml = grp.items.map(function (it) {
        var isActive = st.ui.activeTab === it.id;
        var badgeHtml = "";
        if (it.id === "watchlist") {
          badgeHtml = '<span class="wb-nav-badge">' + wlRows.length + '</span>';
        } else if (it.id === "portfolio") {
          badgeHtml = st.runtime.redacted
            ? '<span class="wb-nav-badge">脱敏</span>'
            : (posCount > 0 ? '<span class="wb-nav-badge">' + posCount + '</span>' : '');
        } else if (it.id === "alerts" && activeAlertsCount > 0) {
          badgeHtml = '<span class="wb-nav-badge wb-nav-badge-alert">' + activeAlertsCount + '</span>';
        } else if (it.id === "announcements" && annCount > 0) {
          badgeHtml = '<span class="wb-nav-badge">' + annCount + '</span>';
        } else if (it.id === "radar" && radar12hCount > 0) {
          badgeHtml = '<span class="wb-nav-badge">' + radar12hCount + '</span>';
        }
        return '<button type="button" role="tab" class="wb-nav-item' + (isActive ? " active" : "") + '" data-tab="' + it.id + '" title="快捷键 ' + it.keyNum + '">' +
          '<span class="wb-nav-item-main">' +
            '<span class="wb-nav-icon">' + (ICONS[it.id] || "") + '</span>' +
            '<span class="wb-nav-label">' + U.esc(it.label) + '</span>' +
          '</span>' +
          badgeHtml +
        '</button>';
      }).join("");

      return '<div class="wb-nav-group">' +
        '<div class="wb-nav-group-label"><span>' + U.esc(grp.title) + '</span><span style="opacity:0.75">' + U.esc(grp.en) + '</span></div>' +
        itemsHtml +
      '</div>';
    }).join("");

    nav.innerHTML = html;
    nav.querySelectorAll("[data-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        setSidebarOpen(false);
        WB.State.setUi({ activeTab: btn.getAttribute("data-tab") });
      });
    });

    // Update Breadcrumb
    var bc = document.getElementById("wb-breadcrumb");
    if (bc) {
      var curTab = FLAT_TABS.find(function (t) { return t.id === st.ui.activeTab; }) || FLAT_TABS[0];
      bc.innerHTML =
        '<span class="wb-bc-group">' + U.esc(curTab.groupTitle) + '</span>' +
        '<span class="wb-bc-sep">/</span>' +
        '<span class="wb-bc-page">' + U.esc(curTab.label) + '</span>';
    }

    // Update Sidebar Bottom System Status Card
    var isSrv = WB.State.isServerMode();
    var meta = (board && board.meta) || {};
    var dot = document.getElementById("wb-status-dot");
    if (dot) dot.classList.toggle("wb-dot-static", !isSrv);

    var updEl = document.getElementById("wb-sys-updated");
    if (updEl) {
      var tStr = String(meta.generatedAtLocal || "—");
      updEl.textContent = tStr.length >= 19 ? tStr.slice(5, 19) : tStr;
      updEl.title = tStr;
    }

    var modeEl = document.getElementById("wb-sys-mode");
    if (modeEl) modeEl.textContent = isSrv ? (st.loading ? "同步中..." : "在线服务") : "静态网站";

    var protEl = document.getElementById("wb-sys-protect");
    if (protEl) {
      if (st.runtime.authEnabled) protEl.textContent = "密码已启用";
      else if (st.runtime.redacted) protEl.textContent = "脱敏公开版";
      else if (isSrv) protEl.textContent = "本机 Token";
      else protEl.textContent = "离线本地";
    }

    var sbRef = document.getElementById("wb-sb-refresh");
    var sbExp = document.getElementById("wb-sb-export");
    var sbOut = document.getElementById("wb-sb-logout");
    if (sbRef) {
      sbRef.classList.toggle("wb-hidden", !isSrv);
      sbRef.disabled = Boolean(st.loading);
    }
    if (sbExp) sbExp.classList.toggle("wb-hidden", !isSrv);
    if (sbOut) sbOut.classList.toggle("wb-hidden", !(isSrv && st.runtime.authEnabled));
  }

  function renderTopControls(st) {
    var ui = st.ui;
    var isSrv = WB.State.isServerMode();
    var modeBadge = document.getElementById("wb-mode-badge");
    if (modeBadge) {
      if (isSrv) {
        modeBadge.textContent = st.loading ? "同步中..." : "在线服务";
        modeBadge.className = "wb-pill wb-pill-live";
      } else {
        modeBadge.textContent = st.runtime.siteMode ? "静态网站" : "静态快照";
        modeBadge.className = "wb-pill wb-pill-accent";
      }
    }

    var redactBadge = document.getElementById("wb-redact-badge");
    if (redactBadge) {
      redactBadge.classList.toggle("wb-hidden", !st.runtime.redacted);
    }

    var authBadge = document.getElementById("wb-auth-badge");
    if (authBadge) {
      authBadge.classList.toggle("wb-hidden", !st.runtime.authEnabled);
    }

    var colorBtn = document.getElementById("wb-btn-color");
    if (colorBtn) {
      var effConv = ui.colorConvention === "intl_green_up" ? "us_green_up" : ui.colorConvention;
      var curC = COLOR_MODES.find(function (m) { return m.id === effConv; }) || COLOR_MODES[0];
      colorBtn.textContent = curC.label;
    }

    var ccySel = document.getElementById("wb-sel-ccy");
    if (ccySel && ccySel.value !== ui.displayCurrency) {
      ccySel.value = ui.displayCurrency;
    }

    var privBtn = document.getElementById("wb-btn-privacy");
    if (privBtn) {
      privBtn.textContent = ui.privacyMode ? "隐身中 ****" : "隐私遮罩";
      privBtn.classList.toggle("wb-btn-soft", Boolean(ui.privacyMode));
    }

    var themeBtn = document.getElementById("wb-btn-theme");
    if (themeBtn) {
      themeBtn.textContent = ui.theme === "dark" ? "暗黑主题" : "浅色 LuCI";
    }

    var refBtn = document.getElementById("wb-btn-refresh");
    var expBtn = document.getElementById("wb-btn-export");
    if (isSrv) {
      if (refBtn) {
        refBtn.classList.remove("wb-hidden");
        refBtn.disabled = Boolean(st.loading);
      }
      if (expBtn) expBtn.classList.remove("wb-hidden");
    }
  }

  function renderBenchmarksAndFx(st) {
    var board = st.board || {};
    var ui = st.ui;
    var bmWrap = document.getElementById("wb-benchmarks");
    if (bmWrap) {
      var list = A.getBenchmarksList(board);
      var shortBmNames = {
        "IDX:SH000300": "沪深300",
        "IDX:HKHSI": "恒指",
        "IDX:HKHSTECH": "恒科指",
        "IDX:USSPX": "标普500",
        "IDX:USNDX": "纳指100"
      };
      bmWrap.innerHTML = list.map(function (b) {
        var q = b.quote || {};
        var cls = U.pctClass(q.pct, b.market, ui.colorConvention);
        var label = shortBmNames[b.symbol] || b.name || b.symbol;
        return '<div class="wb-bench-chip" title="' + U.esc((b.name || b.symbol) + " (" + b.symbol + ")") + '">' +
          '<span class="wb-bench-name">' + U.esc(label) + '</span>' +
          '<span class="wb-num">' + U.esc(U.fmtNum(q.price, 2)) + '</span>' +
          '<span class="wb-num ' + cls + '">' + U.esc(U.fmtPct(q.pct, 2)) + '</span>' +
        '</div>';
      }).join("");
    }

    var fxWrap = document.getElementById("wb-fx-capsule");
    if (fxWrap) {
      var pairs = A.getFxPairs(board.fxRates);
      var asOf = U.getPath(board, "fxRates.asOfDate", "");
      var fxStale = Boolean(U.getPath(board, "fxRates.isStale", false));
      fxWrap.innerHTML = pairs.map(function (p) {
        var tip = "汇率日期 " + asOf + (p.pct !== null ? (" | 日变动 " + U.fmtPct(p.pct, 2)) : "");
        return '<span class="wb-fx-item wb-num" title="' + U.esc(tip) + '">' +
          '<span class="wb-text-muted">' + U.esc(p.label) + '</span> ' +
          '<strong>' + U.esc(U.fmtNum(p.rate, 4)) + '</strong>' +
        '</span>';
      }).join("") + (fxStale ? '<span class="wb-pill wb-pill-amber">汇率缓存</span>' : '');
    }
  }

  function renderGlobalBanners(st) {
    var wrap = document.getElementById("wb-global-banners");
    if (!wrap) return;
    var deg = A.getGlobalDegradationSummary(st.board || {});
    var html = "";
    if (deg.unadjustedSyms.length > 0) {
      html +=
        '<div class="wb-alert-banner wb-banner-unadjusted">' +
          '<span class="wb-banner-icon">⚠</span>' +
          '<div><strong>不复权 K 线降级警示：</strong>以下标的因上游数据源限制降级为 <code>unadjusted</code> 不复权口径：' +
          '<span class="wb-num">' + U.esc(deg.unadjustedSyms.join(", ")) + '</span>（相关技术指标与回测需谨慎解读）。</div>' +
        '</div>';
    }
    if (deg.staleSyms.length > 0 || deg.fxStale) {
      html +=
        '<div class="wb-alert-banner wb-banner-stale">' +
          '<span class="wb-banner-icon">⚠</span>' +
          '<div><strong>本地缓存降级警示 (isStale=true)：</strong>' +
          (deg.staleSyms.length > 0 ? '标的 <span class="wb-num">' + U.esc(deg.staleSyms.join(", ")) + '</span> ' : '') +
          (deg.fxStale ? '及汇率快照 ' : '') +
          '当前使用离线本地缓存数据，非实时最新行情。</div>' +
        '</div>';
    }
    if (deg.ccyMismatchSyms.length > 0) {
      html +=
        '<div class="wb-alert-banner wb-banner-ccy-mismatch">' +
          '<span class="wb-banner-icon">💱</span>' +
          '<div><strong>跨币种财报错配提示：</strong><span class="wb-num">' + U.esc(deg.ccyMismatchSyms.join(", ")) + '</span> 的财报计价币种与股票交易币种不同，动态估值指标已自动通过实时汇率折算。</div>' +
        '</div>';
    }
    wrap.innerHTML = html;
  }

  function renderMain(st) {
    var main = document.getElementById("wb-main");
    if (!main) return;
    var view = WB.Views && WB.Views[st.ui.activeTab];
    if (view && typeof view.render === "function") {
      view.render(main, st);
    } else {
      main.innerHTML = '<div class="wb-empty">视图模块未加载</div>';
    }
  }

  function renderFooter(st) {
    var left = document.getElementById("wb-footer-left");
    if (!left) return;
    var meta = (st.board && st.board.meta) || {};
    var src = (st.board && st.board.sources) || {};
    left.textContent = "生成时间: " + (meta.generatedAtLocal || "—") +
      " | 耗时: " + (meta.elapsedMs !== undefined ? meta.elapsedMs + "ms" : "—") +
      " | Schema v" + ((st.board && st.board.schemaVersion) || "2.1") +
      (src.quote ? (" | 行情源: " + src.quote) : "");
  }

  function renderAll(st, reason) {
    renderSidebar(st);
    renderTopControls(st);
    renderBenchmarksAndFx(st);
    renderGlobalBanners(st);
    if (reason !== "drawer") {
      renderMain(st);
    }
    WB.Drawer.render(st);
    renderFooter(st);
  }

  function bindGlobalEvents() {
    var menuBtn = document.getElementById("wb-btn-menu");
    if (menuBtn) {
      menuBtn.addEventListener("click", function () {
        var sb = document.getElementById("wb-sidebar");
        setSidebarOpen(!(sb && sb.classList.contains("open")));
      });
    }
    var sbClose = document.getElementById("wb-btn-sidebar-close");
    if (sbClose) sbClose.addEventListener("click", function () { setSidebarOpen(false); });
    var sbBackdrop = document.getElementById("wb-sidebar-backdrop");
    if (sbBackdrop) sbBackdrop.addEventListener("click", function () { setSidebarOpen(false); });

    var colorBtn = document.getElementById("wb-btn-color");
    if (colorBtn) {
      colorBtn.addEventListener("click", function () {
        var cur = WB.State.getState().ui.colorConvention;
        var norm = cur === "intl_green_up" ? "us_green_up" : cur;
        var idx = COLOR_MODES.findIndex(function (m) { return m.id === norm; });
        var next = COLOR_MODES[(idx + 1) % COLOR_MODES.length];
        WB.State.setUi({ colorConvention: next.id });
      });
    }

    var ccySel = document.getElementById("wb-sel-ccy");
    if (ccySel) {
      ccySel.addEventListener("change", function () {
        WB.State.setUi({ displayCurrency: ccySel.value });
      });
    }

    var privBtn = document.getElementById("wb-btn-privacy");
    if (privBtn) {
      privBtn.addEventListener("click", function () {
        WB.State.setUi({ privacyMode: !WB.State.getState().ui.privacyMode });
      });
    }

    var themeBtn = document.getElementById("wb-btn-theme");
    if (themeBtn) {
      themeBtn.addEventListener("click", function () {
        var next = WB.State.getState().ui.theme === "dark" ? "light" : "dark";
        WB.State.setUi({ theme: next });
      });
    }

    function onRefresh() {
      WB.State.refreshFromServer("full", false);
    }
    function onExport() {
      global.open("/api/export/snapshot?redact=1", "_blank", "noopener");
    }

    var refBtn = document.getElementById("wb-btn-refresh");
    if (refBtn) refBtn.addEventListener("click", onRefresh);
    var sbRef = document.getElementById("wb-sb-refresh");
    if (sbRef) sbRef.addEventListener("click", onRefresh);

    var expBtn = document.getElementById("wb-btn-export");
    if (expBtn) expBtn.addEventListener("click", onExport);
    var sbExp = document.getElementById("wb-sb-export");
    if (sbExp) sbExp.addEventListener("click", onExport);

    var sbOut = document.getElementById("wb-sb-logout");
    if (sbOut) sbOut.addEventListener("click", function () { WB.State.logout(); });

    var drBackdrop = document.getElementById("wb-drawer-backdrop");
    if (drBackdrop) {
      drBackdrop.addEventListener("click", function () { WB.State.setUi({ drawerSymbol: null }, "drawer"); });
    }

    var modalClose = document.getElementById("wb-modal-close");
    if (modalClose) modalClose.addEventListener("click", closeModal);
    var modalBackdrop = document.getElementById("wb-modal-backdrop");
    if (modalBackdrop) {
      modalBackdrop.addEventListener("click", function (e) {
        if (e.target === modalBackdrop) closeModal();
      });
    }

    var mainStage = document.getElementById("wb-main");
    if (mainStage) {
      mainStage.addEventListener("click", function (e) {
        var cmBtn = e.target && e.target.closest ? e.target.closest("[data-corr-mode]") : null;
        if (cmBtn && WB.Views && WB.Views.factors && typeof WB.Views.factors.switchCorrMode === "function") {
          e.preventDefault();
          WB.Views.factors.switchCorrMode(cmBtn.getAttribute("data-corr-mode"));
        }
      });
    }

    document.addEventListener("keydown", function (e) {
      var tag = e.target && e.target.tagName ? e.target.tagName.toUpperCase() : "";
      if (e.key === "Escape") {
        closeModal();
        setSidebarOpen(false);
        if (WB.State.getState().ui.drawerSymbol) WB.State.setUi({ drawerSymbol: null }, "drawer");
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "/") {
        var search = document.getElementById("wb-wl-search");
        if (search) { e.preventDefault(); search.focus(); }
        return;
      }
      var num = parseInt(e.key, 10);
      if (num >= 1 && num <= FLAT_TABS.length) {
        WB.State.setUi({ activeTab: FLAT_TABS[num - 1].id });
      }
    });
  }

  function boot() {
    WB.State.initFromBootstrap();
    bindGlobalEvents();
    WB.State.subscribe(renderAll);
    renderAll(WB.State.getState(), "init");

    var clocksEl = document.getElementById("wb-clocks");
    WB.Clock.start(clocksEl, function () {
      var b = WB.State.getState().board;
      return b && b.meta ? b.meta.sessions : null;
    });

    if (WB.State.isServerMode()) {
      WB.State.startAutoPolling();
    }
  }

  WB.App = {
    openModal: openModal,
    closeModal: closeModal,
    boot: boot
  };

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot);
    } else {
      boot();
    }
  }
})(typeof window !== "undefined" ? window : globalThis);
