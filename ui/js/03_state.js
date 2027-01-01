/* 03_state.js - Central State Store, Server API Client (X-WB-Token) & Notifications */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;

  var STORAGE_KEY = "wb_ui_prefs_v21_luci";
  var listeners = [];
  var pollTimer = null;
  var notifiedIds = {};

  var state = {
    board: null,
    config: {
      watchlist: null,
      portfolio: null,
      alerts: null,
      settings: null
    },
    runtime: {
      mode: "static",
      apiBase: "",
      apiToken: "",
      pollIntervalSec: 30,
      redacted: false,
      authEnabled: false,
      siteMode: false,
      domain: ""
    },
    ui: {
      activeTab: "watchlist",
      theme: "light",
      colorConvention: "market_adaptive",
      displayCurrency: "NATIVE",
      privacyMode: false,
      sidebarOpen: false,
      drawerSymbol: null,
      selectedSymbol: null,
      // Watchlist filters
      wlMarket: "ALL",
      wlGroup: "ALL",
      wlSearch: "",
      wlSortKey: "symbol",
      wlSortDir: "asc",
      // Technicals view state
      techOverlayMa: true,
      techOverlayBoll: true,
      techSubPane: "MACD",
      // Fundamentals view state
      fundMarket: "ALL",
      fundSelectedSymbol: null,
      // Factors & Correlation view state
      factorMarket: "ALL",
      factorWeights: { value: 20, quality: 25, growth: 20, momentum: 15, lowVol: 10, priceVol: 10 },
      factorSelectedSymbol: null,
      corrMode: "weekly26",
      // DCA view state
      dcaSymbol: "SH:510300",
      dcaAmount: 2000,
      dcaFrequency: "monthly",
      dcaYears: 5,
      dcaFeeRate: 0.001,
      dcaExtraSeries: {},
      // Announcements view state
      annCategory: "ALL",
      annMarket: "ALL",
      annSearch: "",
      // Radar view state (Horizon X & Tech/Stock Radar)
      radarTopic: "ALL",
      radarLang: "ALL",
      radarSource: "ALL",
      radarWindow: "ALL",
      radarSearch: "",
      // Alerts view state
      alertFilter: "ALL"
    },
    loading: false,
    lastPollAt: null
  };

  function loadLocalPrefs() {
    try {
      if (typeof localStorage === "undefined") return {};
      var raw = localStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch (e) {
      return {};
    }
  }

  function saveLocalPrefs() {
    try {
      if (typeof localStorage === "undefined") return;
      var prefs = {
        theme: state.ui.theme,
        colorConvention: state.ui.colorConvention,
        displayCurrency: state.ui.displayCurrency,
        privacyMode: state.ui.privacyMode
      };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch (e) {
      // ignore storage restrictions in file:// or private mode
    }
  }

  function initFromBootstrap() {
    var el = typeof document !== "undefined" ? document.getElementById("wb-bootstrap-data") : null;
    var payload = null;
    if (el && el.textContent) {
      try {
        payload = JSON.parse(el.textContent);
      } catch (e) {
        payload = null;
      }
    }
    if (!payload) return;

    state.board = payload.board || {};
    state.config = payload.config || state.config;
    state.runtime = Object.assign({}, state.runtime, payload.runtime || {});
    if (state.board && state.board.meta && state.board.meta.redacted) {
      state.runtime.redacted = true;
    }

    var cfgSettings = (state.config && state.config.settings) || {};
    var local = loadLocalPrefs();
    state.ui.theme = local.theme || cfgSettings.theme || "light";
    state.ui.colorConvention = local.colorConvention || cfgSettings.colorConvention || "market_adaptive";
    state.ui.displayCurrency = local.displayCurrency || cfgSettings.displayCurrency || "NATIVE";
    state.ui.privacyMode = typeof local.privacyMode === "boolean" ? local.privacyMode : Boolean(cfgSettings.privacyMode);

    if (cfgSettings.factorWeights) {
      state.ui.factorWeights = Object.assign({}, state.ui.factorWeights, cfgSettings.factorWeights);
    }

    var rows = (state.board && state.board.rows) || [];
    if (rows.length > 0) {
      state.ui.selectedSymbol = rows[0].symbol;
      state.ui.fundSelectedSymbol = rows[0].symbol;
      state.ui.factorSelectedSymbol = rows[0].symbol;
    }

    var dcaDef = (state.config && state.config.watchlist && state.config.watchlist.dcaDefaults) || {};
    var boardDca = (state.board && state.board.dca) || {};
    state.ui.dcaSymbol = boardDca.defaultSymbol || dcaDef.defaultSymbol || (rows[0] ? rows[0].symbol : "SH:510300");
    if (U.isNum(dcaDef.amount)) state.ui.dcaAmount = dcaDef.amount;
    if (dcaDef.frequency) state.ui.dcaFrequency = dcaDef.frequency;
    if (U.isNum(dcaDef.years)) state.ui.dcaYears = dcaDef.years;
    if (U.isNum(dcaDef.feeRate)) state.ui.dcaFeeRate = dcaDef.feeRate;

    applyThemeToDom();
  }

  function applyThemeToDom() {
    if (typeof document !== "undefined" && document.documentElement) {
      document.documentElement.setAttribute("data-theme", state.ui.theme === "dark" ? "dark" : "light");
    }
  }

  function getState() {
    return state;
  }

  function subscribe(fn) {
    listeners.push(fn);
    return function () {
      var idx = listeners.indexOf(fn);
      if (idx >= 0) listeners.splice(idx, 1);
    };
  }

  function emit(reason) {
    for (var i = 0; i < listeners.length; i++) {
      try {
        listeners[i](state, reason || "update");
      } catch (e) {
        if (typeof console !== "undefined" && console.error) console.error("[WB]", e);
      }
    }
  }

  function setUi(patch, reason) {
    Object.assign(state.ui, patch);
    if ("theme" in patch || "colorConvention" in patch || "displayCurrency" in patch || "privacyMode" in patch) {
      applyThemeToDom();
      saveLocalPrefs();
    }
    emit(reason || "ui");
  }

  function showToast(message, level) {
    if (typeof document === "undefined") return;
    var stack = document.getElementById("wb-toast-stack");
    if (!stack) return;
    var div = document.createElement("div");
    div.className = "wb-toast" + (level ? " wb-toast-" + level : "");
    div.textContent = String(message || "");
    stack.appendChild(div);
    setTimeout(function () {
      if (div.parentNode) div.parentNode.removeChild(div);
    }, 3600);
  }

  function isServerMode() {
    return state.runtime && state.runtime.mode === "server";
  }

  function apiGet(path) {
    var url = (state.runtime.apiBase || "") + path;
    return fetch(url, {
      method: "GET",
      credentials: "same-origin",
      headers: { "Accept": "application/json" }
    }).then(function (resp) {
      if (resp.status === 401 && state.runtime.authEnabled) {
        global.location.reload();
        throw new Error("登录会话已过期");
      }
      return resp.json().then(function (data) {
        if (!resp.ok) throw new Error((data && data.error) || ("HTTP " + resp.status));
        return data;
      });
    });
  }

  function apiPost(path, body) {
    var url = (state.runtime.apiBase || "") + path;
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-WB-Token": state.runtime.apiToken || ""
      },
      body: JSON.stringify(body || {})
    }).then(function (resp) {
      if (resp.status === 401 && state.runtime.authEnabled) {
        global.location.reload();
        throw new Error("登录会话已过期");
      }
      return resp.json().then(function (data) {
        if (!resp.ok) throw new Error((data && data.error) || ("HTTP " + resp.status));
        return data;
      });
    });
  }

  function logout() {
    if (!isServerMode()) return;
    apiPost("/api/auth/logout", {}).then(function () {
      global.location.reload();
    }).catch(function () {
      global.location.href = "/logout";
    });
  }

  function triggerDesktopNotifications(alertsObj) {
    if (!alertsObj || !Array.isArray(alertsObj.newlyTriggered)) return;
    var list = alertsObj.newlyTriggered;
    var cfgAlerts = (state.config && state.config.alerts) || {};
    for (var i = 0; i < list.length; i++) {
      var a = list[i];
      var key = (a.ruleId || a.id || "") + "::" + (a.symbol || "") + "::" + (a.triggeredAt || a.timestamp || "");
      if (notifiedIds[key]) continue;
      notifiedIds[key] = true;
      var msg = (a.symbol || "") + " " + (a.message || a.note || a.ruleType || "触发预警");
      showToast("预警触发: " + msg, "warn");
      if (cfgAlerts.desktopNotify !== false && typeof Notification !== "undefined" && Notification.permission === "granted") {
        try {
          new Notification("HKFUBASE 盯盘预警 · " + (a.symbol || ""), { body: msg });
        } catch (e) {
          // ignore desktop notification failure
        }
      }
    }
  }

  function refreshFromServer(mode, noCache) {
    if (!isServerMode()) return Promise.resolve();
    state.loading = true;
    emit("loading");
    var req = mode === "quotes"
      ? apiGet("/api/quotes?live=1")
      : apiPost("/api/refresh", { mode: mode || "full", noCache: Boolean(noCache) });
    return req.then(function (data) {
      if (data && data.board) {
        state.board = data.board;
        if (data.config) state.config = Object.assign({}, state.config, data.config);
        state.lastPollAt = new Date().toISOString();
        triggerDesktopNotifications(state.board.alerts);
      }
      state.loading = false;
      emit("board");
      if (mode !== "quotes") showToast("数据刷新完成", "ok");
    }).catch(function (err) {
      state.loading = false;
      emit("loading");
      showToast("刷新失败: " + (err && err.message ? err.message : String(err)), "err");
    });
  }

  function startAutoPolling() {
    if (!isServerMode()) return;
    if (pollTimer) clearInterval(pollTimer);
    var sec = Math.max(10, Math.min(300, Number(state.runtime.pollIntervalSec || 30)));
    pollTimer = setInterval(function () {
      apiGet("/api/quotes").then(function (data) {
        if (data && data.board) {
          state.board = data.board;
          state.lastPollAt = new Date().toISOString();
          triggerDesktopNotifications(state.board.alerts);
          emit("poll");
        }
      }).catch(function () {
        // silent background poll failure
      });
    }, sec * 1000);
  }

  function refreshRadarFromServer(noCache) {
    if (!isServerMode()) return Promise.resolve();
    state.loading = true;
    emit("loading");
    return apiPost("/api/radar/refresh", { noCache: Boolean(noCache) }).then(function (data) {
      if (data && data.radar) {
        state.board = Object.assign({}, state.board || {}, { radar: data.radar });
      }
      state.loading = false;
      emit("board");
      showToast("Horizon 信息雷达已刷新 (" + ((data && data.radar && data.radar.items && data.radar.items.length) || 0) + " 条)", "ok");
    }).catch(function (err) {
      state.loading = false;
      emit("loading");
      showToast("雷达刷新失败: " + (err && err.message ? err.message : String(err)), "err");
    });
  }

  WB.State = {
    initFromBootstrap: initFromBootstrap,
    getState: getState,
    subscribe: subscribe,
    emit: emit,
    setUi: setUi,
    showToast: showToast,
    isServerMode: isServerMode,
    apiGet: apiGet,
    apiPost: apiPost,
    logout: logout,
    refreshFromServer: refreshFromServer,
    refreshRadarFromServer: refreshRadarFromServer,
    startAutoPolling: startAutoPolling
  };
})(typeof window !== "undefined" ? window : globalThis);
