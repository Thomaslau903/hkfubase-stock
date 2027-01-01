/* v8_alerts.js - 5-Category Alert Center, Wildcard '*' & Parameterized RSI Rule Manager */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;

  var RULE_TYPES = {
    price: ["price_gte", "price_lte", "cross_above", "cross_below", "break_52w_high", "break_52w_low"],
    intraday: ["pct_gte", "pct_lte", "amplitude_gte", "intraday_vol_ratio_gte", "turnover_gte"],
    technical: ["macd_golden_cross", "macd_dead_cross", "kdj_golden_cross", "kdj_dead_cross", "price_cross_ma_up", "price_cross_ma_down", "boll_break_up", "boll_break_low", "divergence_bull", "divergence_bear", "mtf_resonance_change"],
    extreme: ["rsi_gte", "rsi_lte", "kdj_j_gte", "kdj_j_lte", "boll_pctb_gte", "boll_pctb_lte", "dd_from_52w_lte", "dca_ma250_bias_lte"],
    event: ["earnings_within_days", "new_financial_report", "announcement_keyword", "ex_dividend_soon"]
  };

  var CAT_LABELS = {
    price: "价格突破",
    intraday: "盘中异动",
    technical: "技术形态",
    extreme: "极值超买超卖",
    event: "财报与事件"
  };

  function openAddRuleModal(st) {
    var cats = Object.keys(RULE_TYPES);
    WB.App.openModal("新增预警规则（支持 * 通配符与参数化 RSI）",
      '<form id="wb-form-alert" class="wb-form-grid">' +
        '<div class="wb-form-field">' +
          '<label>监控标的（Canonical 代码或 * 通配全自选）</label>' +
          '<input class="wb-input" name="symbol" required value="*">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>规则类别</label>' +
          '<select class="wb-select" name="category" id="wb-ar-cat">' +
            cats.map(function (c) { return '<option value="' + c + '">' + U.esc(CAT_LABELS[c]) + ' (' + c + ')</option>'; }).join("") +
          '</select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>规则类型 (ruleType)</label>' +
          '<select class="wb-select" name="ruleType" id="wb-ar-type"></select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>阈值 (threshold，可选)</label>' +
          '<input class="wb-input wb-num" type="number" step="any" name="threshold" placeholder="如 30 / 240 / 5.0">' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>RSI / MA 周期 (period，可选)</label>' +
          '<select class="wb-select" name="period">' +
            '<option value="">无 / 默认</option>' +
            '<option value="6">6</option><option value="12">12</option><option value="14">14</option><option value="20">20</option><option value="24">24</option>' +
          '</select>' +
        '</div>' +
        '<div class="wb-form-field">' +
          '<label>冷却时间(分钟) / 迟滞(%)</label>' +
          '<div style="display:flex;gap:6px"><input class="wb-input wb-num" type="number" name="cooldownMinutes" value="60" style="width:50%"><input class="wb-input wb-num" type="number" step="0.1" name="hysteresisPct" value="0.2" style="width:50%"></div>' +
        '</div>' +
        '<div class="wb-form-field wb-span-2">' +
          '<label>备注说明</label>' +
          '<input class="wb-input" name="note" placeholder="如 全自选 RSI(14)<=30 超卖预警">' +
        '</div>' +
        '<div class="wb-form-field wb-span-2" style="flex-direction:row;justify-content:flex-end;gap:8px;margin-top:6px">' +
          '<button type="button" class="wb-btn" id="wb-ar-cancel">取消</button>' +
          '<button type="submit" class="wb-btn wb-btn-accent">保存规则</button>' +
        '</div>' +
      '</form>',
      function (bodyEl) {
        var catSel = bodyEl.querySelector("#wb-ar-cat");
        var typeSel = bodyEl.querySelector("#wb-ar-type");
        function populateTypes() {
          var list = RULE_TYPES[catSel.value] || [];
          typeSel.innerHTML = list.map(function (t) { return '<option value="' + t + '">' + t + '</option>'; }).join("");
        }
        populateTypes();
        catSel.addEventListener("change", populateTypes);

        var cancelBtn = bodyEl.querySelector("#wb-ar-cancel");
        if (cancelBtn) cancelBtn.addEventListener("click", WB.App.closeModal);
        var form = bodyEl.querySelector("#wb-form-alert");
        form.addEventListener("submit", function (e) {
          e.preventDefault();
          var fd = new FormData(form);
          var cfg = JSON.parse(JSON.stringify((st.config && st.config.alerts) || { schemaVersion: 2, globalCooldownMinutes: 60, desktopNotify: true, soundAlert: false, rules: [] }));
          var params = {};
          var th = String(fd.get("threshold") || "").trim();
          if (th !== "") params.threshold = Number(th);
          var pd = String(fd.get("period") || "").trim();
          if (pd !== "") params.period = Number(pd);

          cfg.rules = cfg.rules || [];
          cfg.rules.push({
            id: "alrt_" + Date.now().toString(36),
            enabled: true,
            symbol: String(fd.get("symbol") || "*").trim(),
            category: String(fd.get("category") || "price"),
            ruleType: String(fd.get("ruleType") || "price_gte"),
            params: params,
            triggerMode: "edge",
            cooldownMinutes: Number(fd.get("cooldownMinutes") || 60),
            hysteresisPct: Number(fd.get("hysteresisPct") || 0.2),
            note: String(fd.get("note") || "").trim()
          });

          WB.State.apiPost("/api/config/alerts", cfg).then(function (resp) {
            WB.App.closeModal();
            if (resp && resp.board) {
              st.board = resp.board;
              if (resp.config) st.config = Object.assign({}, st.config, resp.config);
              WB.State.emit("board");
            }
            WB.State.showToast("预警规则已保存", "ok");
          }).catch(function (err) {
            WB.State.showToast("保存失败: " + err.message, "err");
          });
        });
      }
    );
  }

  function render(container, st) {
    var board = st.board || {};
    var alerts = board.alerts || { activeAlerts: [], newlyTriggered: [], recentHistory: [] };
    var active = Array.isArray(alerts.activeAlerts) ? alerts.activeAlerts : [];
    var newly = Array.isArray(alerts.newlyTriggered) ? alerts.newlyTriggered : [];
    var history = Array.isArray(alerts.recentHistory) ? alerts.recentHistory : [];
    var cfgAlerts = (st.config && st.config.alerts) || { rules: [] };
    var rules = Array.isArray(cfgAlerts.rules) ? cfgAlerts.rules : [];

    var notifState = typeof Notification !== "undefined" ? Notification.permission : "unsupported";

    var html =
      '<div class="wb-grid-kpi">' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>当前活跃预警</span></div><div class="wb-kpi-value wb-num ' + (active.length > 0 ? "wb-text-amber" : "") + '">' + active.length + '</div><div class="wb-kpi-sub">本轮新触发 ' + newly.length + ' 条</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>已配置规则总数</span></div><div class="wb-kpi-value wb-num">' + rules.length + '</div><div class="wb-kpi-sub">通配符 * 按 ruleId::symbol 独立隔离状态</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>历史触发记录</span></div><div class="wb-kpi-value wb-num">' + history.length + '</div><div class="wb-kpi-sub">冷却与迟滞防抖由后端纯引擎托管</div></div>' +
        '<div class="wb-kpi-card"><div class="wb-kpi-label"><span>桌面通知权限</span></div><div class="wb-kpi-value" style="font-size:15px">' + U.esc(notifState) + '</div>' +
          '<div class="wb-kpi-sub"><button type="button" class="wb-btn wb-btn-sm" id="wb-req-notif">授权桌面通知</button></div></div>' +
      '</div>';

    // Active Alerts List
    html +=
      '<div class="wb-card" style="margin-bottom:14px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">当前活跃预警 (' + active.length + ')</h3>' +
          (WB.State.isServerMode() && active.length > 0 ? '<button type="button" class="wb-btn wb-btn-sm" id="wb-ack-alerts">全部已读确认</button>' : '') +
        '</div>' +
        (active.length === 0
          ? '<div class="wb-empty">当前无活跃触发预警，系统正持续按 5 维规则监控</div>'
          : '<div class="wb-table-wrap"><table class="wb-table"><thead><tr><th class="wb-left">标的</th><th class="wb-left">规则</th><th class="wb-left">触发详情</th><th>触发值</th><th>触发时间</th></tr></thead><tbody>' +
            active.map(function (ev) {
              return '<tr class="wb-row-click" data-open-drawer="' + U.esc(ev.symbol || "") + '">' +
                '<td class="wb-left wb-num"><strong>' + U.esc(ev.symbol || "—") + '</strong></td>' +
                '<td class="wb-left"><span class="wb-pill wb-pill-amber">' + U.esc(ev.category || "") + '</span> <code>' + U.esc(ev.ruleType || "") + '</code></td>' +
                '<td class="wb-left">' + U.esc(ev.message || ev.note || "条件满足") + '</td>' +
                '<td class="wb-num">' + U.esc(ev.value !== undefined && ev.value !== null ? U.fmtNum(ev.value, 2) : "—") + '</td>' +
                '<td class="wb-num wb-text-muted">' + U.esc(ev.triggeredAt || ev.timestamp || "—") + '</td>' +
              '</tr>';
            }).join("") +
            '</tbody></table></div>') +
      '</div>';

    // Rules Manager
    html +=
      '<div class="wb-card">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">5 类预警规则配置表 (config/alerts.json)</h3>' +
          (WB.State.isServerMode() ? '<button type="button" class="wb-btn wb-btn-accent" id="wb-add-rule">+ 新增规则</button>' : '') +
        '</div>' +
        '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>' +
          '<th class="wb-center">状态</th>' +
          '<th class="wb-left">标的</th>' +
          '<th class="wb-left">类别 / 类型</th>' +
          '<th class="wb-left">参数 (params)</th>' +
          '<th>模式 / 冷却 / 迟滞</th>' +
          '<th class="wb-left">备注</th>' +
          (WB.State.isServerMode() ? '<th class="wb-center">操作</th>' : '') +
        '</tr></thead><tbody>' +
        (rules.length === 0
          ? '<tr><td colspan="7" class="wb-empty">暂无预警规则</td></tr>'
          : rules.map(function (r) {
              return '<tr>' +
                '<td class="wb-center"><span class="wb-pill ' + (r.enabled ? "wb-pill-live" : "wb-pill-muted") + '">' + (r.enabled ? "启用" : "停用") + '</span></td>' +
                '<td class="wb-left wb-num"><strong>' + U.esc(r.symbol) + '</strong>' + (r.symbol === "*" ? ' <span class="wb-pill wb-pill-purple">全自选</span>' : '') + '</td>' +
                '<td class="wb-left"><span class="wb-pill wb-pill-muted">' + U.esc(CAT_LABELS[r.category] || r.category) + '</span> <code>' + U.esc(r.ruleType) + '</code></td>' +
                '<td class="wb-left wb-num">' + U.esc(JSON.stringify(r.params || {})) + '</td>' +
                '<td class="wb-num">' + U.esc((r.triggerMode || "edge") + " / " + (r.cooldownMinutes || 60) + "m / " + (r.hysteresisPct || 0) + "%") + '</td>' +
                '<td class="wb-left">' + U.esc(r.note || "—") + '</td>' +
                (WB.State.isServerMode()
                  ? '<td class="wb-center"><button type="button" class="wb-btn wb-btn-sm" data-tog-rule="' + U.esc(r.id) + '">' + (r.enabled ? "停用" : "启用") + '</button> <button type="button" class="wb-btn wb-btn-sm wb-btn-danger" data-del-rule="' + U.esc(r.id) + '">删除</button></td>'
                  : '') +
              '</tr>';
            }).join("")) +
        '</tbody></table></div>' +
      '</div>';

    container.innerHTML = html;

    var notifBtn = container.querySelector("#wb-req-notif");
    if (notifBtn) {
      notifBtn.addEventListener("click", function () {
        if (typeof Notification === "undefined") {
          WB.State.showToast("当前浏览器不支持桌面通知", "warn");
          return;
        }
        Notification.requestPermission().then(function () { WB.State.emit("ui"); });
      });
    }

    var addBtn = container.querySelector("#wb-add-rule");
    if (addBtn) addBtn.addEventListener("click", function () { openAddRuleModal(st); });

    var ackBtn = container.querySelector("#wb-ack-alerts");
    if (ackBtn) {
      ackBtn.addEventListener("click", function () {
        WB.State.apiPost("/api/alerts/ack", { all: true }).then(function () {
          WB.State.showToast("已确认活跃预警", "ok");
          WB.State.refreshFromServer("quotes");
        }).catch(function (err) { WB.State.showToast("操作失败: " + err.message, "err"); });
      });
    }

    container.querySelectorAll("[data-tog-rule]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-tog-rule");
        var cfg = JSON.parse(JSON.stringify(cfgAlerts));
        cfg.rules = (cfg.rules || []).map(function (r) {
          if (r.id === id) r.enabled = !r.enabled;
          return r;
        });
        WB.State.apiPost("/api/config/alerts", cfg).then(function (resp) {
          if (resp && resp.board) {
            st.board = resp.board;
            if (resp.config) st.config = Object.assign({}, st.config, resp.config);
            WB.State.emit("board");
          }
        }).catch(function (err) { WB.State.showToast("更新失败: " + err.message, "err"); });
      });
    });

    container.querySelectorAll("[data-del-rule]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var id = btn.getAttribute("data-del-rule");
        var cfg = JSON.parse(JSON.stringify(cfgAlerts));
        cfg.rules = (cfg.rules || []).filter(function (r) { return r.id !== id; });
        WB.State.apiPost("/api/config/alerts", cfg).then(function (resp) {
          if (resp && resp.board) {
            st.board = resp.board;
            if (resp.config) st.config = Object.assign({}, st.config, resp.config);
            WB.State.emit("board");
          }
          WB.State.showToast("规则已删除", "ok");
        }).catch(function (err) { WB.State.showToast("删除失败: " + err.message, "err"); });
      });
    });

    container.querySelectorAll("tr[data-open-drawer]").forEach(function (tr) {
      tr.addEventListener("click", function () {
        var sym = tr.getAttribute("data-open-drawer");
        if (sym) WB.State.setUi({ drawerSymbol: sym }, "drawer");
      });
    });
  }

  WB.Views = WB.Views || {};
  WB.Views.alerts = { render: render };
})(typeof window !== "undefined" ? window : globalThis);
