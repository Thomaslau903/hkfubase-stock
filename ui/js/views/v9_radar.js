/* v9_radar.js - Horizon-Inspired Information Radar (X / Bilingual Tech & Stock Hot Discussions) */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;
  var A = WB.Adapter;

  var TOPIC_META = {
    ai: { label: "人工智能", en: "AI", pill: "wb-pill-accent" },
    robotics: { label: "机器人", en: "Robotics", pill: "wb-pill-green" },
    cybersecurity: { label: "网络安全", en: "Cybersecurity", pill: "wb-pill-red" },
    musk: { label: "马斯克", en: "Elon Musk", pill: "wb-pill-amber" },
    baimao: { label: "白毛股神", en: "Serenity", pill: "wb-pill-purple" },
    hot_markets: { label: "股市科技热议", en: "Markets", pill: "wb-pill-muted" }
  };

  function fmtRelAge(ageHours, publishedUtc) {
    if (U.isNum(ageHours)) {
      if (ageHours < 1) return Math.max(1, Math.round(ageHours * 60)) + " 分钟前";
      if (ageHours < 24) return ageHours.toFixed(1).replace(/\.0$/, "") + " 小时前";
      var days = Math.floor(ageHours / 24);
      var remH = Math.round(ageHours - days * 24);
      return days + " 天" + (remH > 0 ? " " + remH + " 小时" : "") + "前";
    }
    if (publishedUtc) return String(publishedUtc).slice(5, 16).replace("T", " ");
    return "时间未知";
  }

  function scoreBadgeClass(score) {
    if (score >= 8.5) return "wb-radar-score-hot";
    if (score >= 7.0) return "wb-radar-score-high";
    return "wb-radar-score-watch";
  }

  function scoreTierLabel(tier) {
    if (tier === "GROUNDBREAKING") return "重磅";
    if (tier === "HIGH_SIGNAL") return "高信噪";
    return "关注";
  }

  function sourceBadgeHtml(it) {
    var st = it.sourceType || "news";
    var name = it.sourceName || "Web";
    if (st === "x") {
      return '<span class="wb-radar-src wb-radar-src-x">𝕏 ' + U.esc(it.authorHandle ? it.authorHandle : "X.com") + '</span>';
    }
    if (st === "community") {
      return '<span class="wb-radar-src wb-radar-src-comm">' + U.esc(name) + '</span>';
    }
    if (st === "flash") {
      return '<span class="wb-radar-src wb-radar-src-flash">' + U.esc(name) + '</span>';
    }
    return '<span class="wb-radar-src wb-radar-src-news">' + U.esc(name) + '</span>';
  }

  function copyTextFallback(text) {
    if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () {
        WB.State.showToast("已复制 12 小时 Horizon 情报简报 (Markdown)", "ok");
      }).catch(function () {
        WB.State.showToast("复制失败，请手动选中复制", "warn");
      });
    }
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      WB.State.showToast("已复制 12 小时 Horizon 情报简报 (Markdown)", "ok");
    } catch (e) {
      WB.State.showToast("当前浏览器不支持一键复制", "warn");
    }
  }

  function renderAiBriefBanner(aiBrief) {
    if (!aiBrief || !aiBrief.summary) return "";
    var bullets = Array.isArray(aiBrief.highlights) ? aiBrief.highlights : [];
    var bulletsHtml = bullets.slice(0, 6).map(function (b) {
      return '<li>' + U.esc(String(b)) + '</li>';
    }).join("");
    return (
      '<div class="wb-card wb-radar-ai-banner" style="margin-bottom:12px">' +
        '<div class="wb-card-header" style="margin-bottom:8px;padding-bottom:7px">' +
          '<h3 class="wb-card-title">' +
            '<span class="wb-pill wb-pill-accent">Horizon AI 12h 深度研报</span> ' +
            U.esc(aiBrief.title || "X 与科技股市 12 小时定时深度复盘") +
          '</h3>' +
          '<span class="wb-text-muted wb-num" style="font-size:11.5px">生成于 ' + U.esc(aiBrief.generatedAtLocal || aiBrief.generatedAtUtc || "") + '</span>' +
        '</div>' +
        '<div class="wb-radar-ai-summary">' + U.esc(aiBrief.summary) + '</div>' +
        (bulletsHtml ? '<ul class="wb-radar-ai-list">' + bulletsHtml + '</ul>' : '') +
      '</div>'
    );
  }

  function render(container, st) {
    var board = st.board || {};
    var ui = st.ui;
    var radar = board.radar || null;
    var isSrv = WB.State.isServerMode();

    if (!radar || !Array.isArray(radar.items)) {
      container.innerHTML =
        '<div class="wb-card">' +
          '<div class="wb-card-header"><h3 class="wb-card-title">Horizon 信息雷达 (X / 科技股市)</h3></div>' +
          '<div class="wb-empty">当前快照尚未包含信息雷达数据，请点击「刷新数据」或运行 <code>python watchboard.py --no-cache</code> 获取最新 X 与中英文科技股市情报。</div>' +
        '</div>';
      return;
    }

    var allItems = radar.items || [];
    var brief = radar.brief12h || {};
    var sections = brief.sections || [];
    var hotTickers = brief.hotTickers || [];
    var health = radar.sourceHealth || [];
    var okSrc = health.filter(function (h) { return h.status === "ok"; }).length;

    // Build quick lookup of watchlist symbols so matched tickers can open Panoramic Drawer directly
    var wlSet = {};
    A.getRows(board).forEach(function (r) {
      if (r && r.symbol) wlSet[r.symbol] = true;
    });

    // Apply interactive filters
    var topicFilter = ui.radarTopic || "ALL";
    var langFilter = ui.radarLang || "ALL";
    var srcFilter = ui.radarSource || "ALL";
    var winFilter = ui.radarWindow || "ALL";
    var q = (ui.radarSearch || "").trim().toLowerCase();

    var filtered = allItems.filter(function (it) {
      if (winFilter === "12H" && !it.in12h) return false;
      if (winFilter === "24H" && (!U.isNum(it.ageHours) || it.ageHours > 24)) return false;
      if (topicFilter !== "ALL" && (!Array.isArray(it.topics) || it.topics.indexOf(topicFilter) < 0)) return false;
      if (langFilter !== "ALL" && it.lang !== langFilter) return false;
      if (srcFilter === "X" && it.sourceType !== "x") return false;
      if (srcFilter === "MEDIA" && it.sourceType !== "news") return false;
      if (srcFilter === "COMM" && it.sourceType !== "community" && it.sourceType !== "flash") return false;
      if (q) {
        var hay = (
          (it.title || "") + " " +
          (it.summary || "") + " " +
          (it.authorHandle || "") + " " +
          (it.authorLabel || "") + " " +
          (it.sourceName || "") + " " +
          (Array.isArray(it.tickers) ? it.tickers.join(" ") : "")
        ).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });

    var muskCnt = allItems.filter(function (x) { return (x.topics || []).indexOf("musk") >= 0; }).length;
    var baimaoCnt = allItems.filter(function (x) { return (x.topics || []).indexOf("baimao") >= 0; }).length;

    // 1. KPI Strip
    var hotTkHtml = hotTickers.slice(0, 4).map(function (t) {
      var inWl = Boolean(wlSet[t.symbol]);
      return '<button type="button" class="wb-radar-tk-chip' + (inWl ? " wb-radar-tk-wl" : "") + '" data-radar-tk="' + U.esc(t.symbol) + '" title="' + (inWl ? "点击打开该标的穿透抽屉" : "点击筛选该标的讨论") + '">' +
        U.esc(t.symbol.replace(/^US:/, "$")) + ' <span>' + t.mentions + '</span></button>';
    }).join("") || '<span class="wb-text-muted">—</span>';

    var html =
      '<div class="wb-radar-kpi-grid" style="margin-bottom:12px">' +
        '<div class="wb-kpi-card">' +
          '<div class="wb-kpi-label"><span>高信噪情报总量</span><span class="wb-pill wb-pill-accent">Horizon 评分</span></div>' +
          '<div class="wb-kpi-value wb-num">' + allItems.length + ' <span style="font-size:12px;font-weight:500;color:var(--text-secondary)">条 (12h内 ' + (brief.count12h || 0) + ')</span></div>' +
          '<div class="wb-kpi-sub">中文 ' + (brief.zhCount || 0) + ' 条 · English ' + (brief.enCount || 0) + ' 条</div>' +
        '</div>' +
        '<div class="wb-kpi-card">' +
          '<div class="wb-kpi-label"><span>X (Twitter) 精选动态</span><span class="wb-radar-src wb-radar-src-x" style="padding:1px 6px">𝕏 优先</span></div>' +
          '<div class="wb-kpi-value wb-num">' + (brief.xCount || 0) + ' <span style="font-size:12px;font-weight:500;color:var(--text-secondary)">条直采</span></div>' +
          '<div class="wb-kpi-sub">模式: ' + U.esc(radar.xProviderMode === "zero_key_x_index" ? "零密鑰 X 实时索引" : (radar.xProviderMode || "live")) + '</div>' +
        '</div>' +
        '<div class="wb-kpi-card">' +
          '<div class="wb-kpi-label"><span>重点人物追踪</span><span class="wb-pill wb-pill-amber">VIP KOL</span></div>' +
          '<div class="wb-kpi-value wb-num" style="font-size:16px">马斯克 ' + muskCnt + ' · 白毛股神 ' + baimaoCnt + '</div>' +
          '<div class="wb-kpi-sub">@elonmusk · @aleabitoreddit (Serenity)</div>' +
        '</div>' +
        '<div class="wb-kpi-card">' +
          '<div class="wb-kpi-label"><span>X 热议关联标的</span><span class="wb-pill wb-pill-green">点击穿透</span></div>' +
          '<div class="wb-radar-tk-wrap">' + hotTkHtml + '</div>' +
          '<div class="wb-kpi-sub">带蓝标为已入自选股，可直接看全景</div>' +
        '</div>' +
        '<div class="wb-kpi-card">' +
          '<div class="wb-kpi-label"><span>12 小时汇报节律</span><span class="wb-pill ' + (radar.isStale ? "wb-pill-amber" : "wb-pill-green") + '">' + okSrc + '/' + health.length + ' 源在线</span></div>' +
          '<div class="wb-kpi-value wb-num" style="font-size:14.5px">' + U.esc(brief.nextScheduledLocal ? brief.nextScheduledLocal.slice(5) : "08:00 / 20:00") + '</div>' +
          '<div class="wb-kpi-sub">更新: ' + U.esc(String(radar.generatedAtLocal || "—").slice(5)) + '</div>' +
        '</div>' +
      '</div>';

    // 2. Optional AI Deep 12h Brief Banner (populated by Antigravity 12h scheduled automation)
    html += renderAiBriefBanner(brief.aiCuratedBrief);

    // 3. 12-Hour Six-Topic Horizon Executive Digest Card
    html +=
      '<div class="wb-card" style="margin-bottom:12px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">Horizon 12 小时专题速览 <span class="wb-text-muted" style="font-weight:500;font-size:11.5px">(Inspired by Thysrael/Horizon · Less noise, more signal)</span></h3>' +
          '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">' +
            '<button type="button" id="wb-radar-copy-md" class="wb-btn wb-btn-sm">复制 12h 简报 (Markdown)</button>' +
            (isSrv ? '<button type="button" id="wb-radar-refresh" class="wb-btn wb-btn-accent wb-btn-sm"' + (st.loading ? " disabled" : "") + '>' + (st.loading ? "抓取中..." : "立即刷新雷达") + '</button>' : '') +
          '</div>' +
        '</div>' +
        '<div class="wb-radar-digest-grid">';

    for (var sIdx = 0; sIdx < sections.length; sIdx++) {
      var sec = sections[sIdx];
      var tm = TOPIC_META[sec.topicId] || { label: sec.label, en: sec.en, pill: "wb-pill-muted" };
      var isSel = topicFilter === sec.topicId;
      var hlHtml = (sec.highlights || []).slice(0, 2).map(function (h) {
        var safeU = typeof h.url === "string" && (h.url.indexOf("https://") === 0 || h.url.indexOf("http://") === 0);
        var inner = '<span class="wb-radar-mini-score">' + U.esc(U.fmtNum(h.score, 1)) + '</span> ' +
          (h.authorHandle ? '<strong style="color:var(--accent-strong)">' + U.esc(h.authorHandle) + '</strong> ' : '') +
          U.esc(h.title);
        return '<li class="wb-radar-digest-li">' +
          (safeU ? '<a href="' + U.esc(h.url) + '" target="_blank" rel="noopener noreferrer">' + inner + '</a>' : '<span>' + inner + '</span>') +
        '</li>';
      }).join("");

      html +=
        '<div class="wb-radar-digest-box' + (isSel ? " active" : "") + '">' +
          '<div class="wb-radar-digest-head">' +
            '<button type="button" class="wb-radar-topic-jump" data-radar-topic="' + U.esc(sec.topicId) + '">' +
              '<span class="wb-pill ' + tm.pill + '">' + U.esc(sec.label) + '</span>' +
              '<span class="wb-text-muted" style="font-size:11px">' + U.esc(sec.en || "") + '</span>' +
            '</button>' +
            '<span class="wb-num wb-text-sec" style="font-size:11px">' + sec.totalCount + ' 条' + (sec.count12h > 0 ? ' · <strong style="color:var(--accent)">' + sec.count12h + ' 新</strong>' : '') + '</span>' +
          '</div>' +
          (hlHtml ? '<ul class="wb-radar-digest-ul">' + hlHtml + '</ul>' : '<div class="wb-text-muted" style="font-size:11.5px;padding:6px 0">当前窗口暂无新增高信噪动态</div>') +
        '</div>';
    }
    html += '</div></div>';

    // 4. Filter Toolbar
    html +=
      '<div class="wb-toolbar">' +
        '<div class="wb-chip-group">' +
          '<button type="button" class="wb-chip' + (topicFilter === "ALL" ? " active" : "") + '" data-radar-topic="ALL">全部专题 (' + allItems.length + ')</button>' +
          Object.keys(TOPIC_META).map(function (tid) {
            return '<button type="button" class="wb-chip' + (topicFilter === tid ? " active" : "") + '" data-radar-topic="' + tid + '">' + U.esc(TOPIC_META[tid].label) + '</button>';
          }).join("") +
        '</div>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">' +
          '<select id="wb-radar-win" class="wb-select">' +
            '<option value="ALL"' + (winFilter === "ALL" ? " selected" : "") + '>全部时间窗口</option>' +
            '<option value="12H"' + (winFilter === "12H" ? " selected" : "") + '>仅 12 小时内 (' + (brief.count12h || 0) + ')</option>' +
            '<option value="24H"' + (winFilter === "24H" ? " selected" : "") + '>近 24 小时</option>' +
          '</select>' +
          '<select id="wb-radar-lang" class="wb-select">' +
            '<option value="ALL"' + (langFilter === "ALL" ? " selected" : "") + '>中英双语</option>' +
            '<option value="zh"' + (langFilter === "zh" ? " selected" : "") + '>仅中文 (' + (brief.zhCount || 0) + ')</option>' +
            '<option value="en"' + (langFilter === "en" ? " selected" : "") + '>仅 English (' + (brief.enCount || 0) + ')</option>' +
          '</select>' +
          '<select id="wb-radar-src" class="wb-select">' +
            '<option value="ALL"' + (srcFilter === "ALL" ? " selected" : "") + '>全部渠道</option>' +
            '<option value="X"' + (srcFilter === "X" ? " selected" : "") + '>𝕏 X (Twitter)</option>' +
            '<option value="MEDIA"' + (srcFilter === "MEDIA" ? " selected" : "") + '>科技 / 网安媒体</option>' +
            '<option value="COMM"' + (srcFilter === "COMM" ? " selected" : "") + '>社区 & 7×24 快讯</option>' +
          '</select>' +
          '<input id="wb-radar-search" type="search" class="wb-input" placeholder="搜关键词 / @KOL / $代码..." value="' + U.esc(ui.radarSearch || "") + '" style="width:190px">' +
        '</div>' +
      '</div>';

    // 5. Filtered Signal Feed
    html +=
      '<div class="wb-card" style="margin-bottom:12px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">X 与中英文科技股市信号流 (' + filtered.length + ' / ' + allItems.length + ')</h3>' +
          '<span class="wb-text-muted" style="font-size:11.5px">已自动过滤水贴与喊单垃圾 · 点击关联股票标签可穿透看盘</span>' +
        '</div>';

    if (filtered.length === 0) {
      html += '<div class="wb-empty">当前筛选条件下暂无匹配情报，可放宽时间窗口或切换专题查看。</div>';
    } else {
      for (var i = 0; i < filtered.length; i++) {
        var it = filtered[i];
        var hasSafe = typeof it.url === "string" && (it.url.indexOf("https://") === 0 || it.url.indexOf("http://") === 0);
        var titleEl = hasSafe
          ? '<a class="wb-radar-title" href="' + U.esc(it.url) + '" target="_blank" rel="noopener noreferrer">' + U.esc(it.title) + '</a>'
          : '<div class="wb-radar-title">' + U.esc(it.title) + '</div>';

        var topicPills = (it.topics || []).map(function (tid) {
          var m = TOPIC_META[tid] || { label: tid, pill: "wb-pill-muted" };
          return '<span class="wb-pill ' + m.pill + '">' + U.esc(m.label) + '</span>';
        }).join("");

        var tkPills = (it.tickers || []).map(function (sym) {
          var inWl = Boolean(wlSet[sym]);
          return '<button type="button" class="wb-radar-tk-chip' + (inWl ? " wb-radar-tk-wl" : "") + '" data-radar-tk="' + U.esc(sym) + '">' + U.esc(sym) + '</button>';
        }).join("");

        html +=
          '<div class="wb-radar-item">' +
            '<div class="wb-radar-score-col">' +
              '<div class="wb-radar-score ' + scoreBadgeClass(it.score) + ' wb-num">' + U.esc(U.fmtNum(it.score, 1)) + '</div>' +
              '<div class="wb-radar-tier">' + U.esc(scoreTierLabel(it.tier)) + '</div>' +
            '</div>' +
            '<div class="wb-radar-body">' +
              '<div class="wb-radar-head-row">' +
                sourceBadgeHtml(it) +
                '<span class="wb-pill wb-pill-muted">' + (it.lang === "zh" ? "中文" : "EN") + '</span>' +
                (it.in12h ? '<span class="wb-pill wb-pill-green">12h内</span>' : '') +
                topicPills +
                '<span class="wb-text-muted wb-num" style="margin-left:auto;font-size:11px">' + U.esc(fmtRelAge(it.ageHours, it.publishedUtc)) + '</span>' +
              '</div>' +
              titleEl +
              (it.summary ? '<div class="wb-radar-summary">' + U.esc(it.summary) + '</div>' : '') +
              (tkPills ? '<div class="wb-radar-foot-row"><span class="wb-text-muted" style="font-size:11px">关联标的:</span>' + tkPills + '</div>' : '') +
            '</div>' +
          '</div>';
      }
    }
    html += '</div>';

    // 6. Collapsible Source Health & Optional X API Config Info
    html +=
      '<details class="wb-card wb-radar-health-box">' +
        '<summary class="wb-radar-health-summary">' +
          '<span>情报源健康监控 (' + okSrc + '/' + health.length + ' 渠道正常 · 耗时 ' + U.esc(U.fmtNum(radar.elapsedMs, 0)) + 'ms)</span>' +
          '<span class="wb-text-muted" style="font-size:11px">支持零密鑰运行，也兼容可选 TWITTERAPI_IO_KEY / X_BEARER_TOKEN 增强</span>' +
        '</summary>' +
        '<div class="wb-table-wrap" style="margin-top:10px">' +
          '<table class="wb-table">' +
            '<thead><tr><th>渠道名称</th><th>类型</th><th>状态</th><th class="wb-num">抓取条数</th><th class="wb-num">耗时</th><th>备注</th></tr></thead>' +
            '<tbody>' +
              health.map(function (h) {
                return '<tr>' +
                  '<td><strong>' + U.esc(h.name || h.id) + '</strong></td>' +
                  '<td><span class="wb-pill wb-pill-muted">' + U.esc(h.type || "—") + '</span></td>' +
                  '<td><span class="wb-pill ' + (h.status === "ok" ? "wb-pill-green" : "wb-pill-amber") + '">' + (h.status === "ok" ? "正常" : "降级") + '</span></td>' +
                  '<td class="wb-num">' + U.esc(String(h.fetched || 0)) + '</td>' +
                  '<td class="wb-num">' + U.esc(U.fmtNum(h.elapsedMs, 0)) + ' ms</td>' +
                  '<td class="wb-text-muted" style="font-size:11px">' + U.esc(h.error || "OK") + '</td>' +
                '</tr>';
              }).join("") +
            '</tbody>' +
          '</table>' +
        '</div>' +
      '</details>';

    container.innerHTML = html;

    // Event bindings
    container.querySelectorAll("[data-radar-topic]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var next = btn.getAttribute("data-radar-topic");
        if (next === ui.radarTopic && next !== "ALL") next = "ALL";
        WB.State.setUi({ radarTopic: next });
      });
    });

    container.querySelectorAll("[data-radar-tk]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var sym = btn.getAttribute("data-radar-tk");
        if (wlSet[sym]) {
          WB.State.setUi({ drawerSymbol: sym }, "drawer");
        } else {
          WB.State.setUi({ radarSearch: sym.replace(/^US:/, "") });
        }
      });
    });

    var winSel = container.querySelector("#wb-radar-win");
    if (winSel) winSel.addEventListener("change", function () { WB.State.setUi({ radarWindow: winSel.value }); });
    var langSel = container.querySelector("#wb-radar-lang");
    if (langSel) langSel.addEventListener("change", function () { WB.State.setUi({ radarLang: langSel.value }); });
    var srcSel = container.querySelector("#wb-radar-src");
    if (srcSel) srcSel.addEventListener("change", function () { WB.State.setUi({ radarSource: srcSel.value }); });
    var sInp = container.querySelector("#wb-radar-search");
    if (sInp) sInp.addEventListener("input", U.debounce(function () { WB.State.setUi({ radarSearch: sInp.value }); }, 150));

    var copyBtn = container.querySelector("#wb-radar-copy-md");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        copyTextFallback(brief.markdown || "暂无 12 小时简报内容");
      });
    }

    var refBtn = container.querySelector("#wb-radar-refresh");
    if (refBtn && WB.State.refreshRadarFromServer) {
      refBtn.addEventListener("click", function () {
        WB.State.refreshRadarFromServer(true);
      });
    }
  }

  WB.Views = WB.Views || {};
  WB.Views.radar = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
