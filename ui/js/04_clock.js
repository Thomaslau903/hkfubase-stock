/* 04_clock.js - Three-Market Auto-DST Live Clock Engine (CN / HK / US) */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});
  var U = WB.Utils;

  var MARKETS = [
    { id: "CN", label: "A股", tz: "Asia/Shanghai" },
    { id: "HK", label: "港股", tz: "Asia/Hong_Kong" },
    { id: "US", label: "美股", tz: "America/New_York" }
  ];

  function getZonedParts(date, timeZone) {
    try {
      var fmt = new Intl.DateTimeFormat("en-US", {
        timeZone: timeZone,
        weekday: "short",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
        timeZoneName: "shortOffset"
      });
      var parts = fmt.formatToParts(date);
      var map = {};
      for (var i = 0; i < parts.length; i++) {
        map[parts[i].type] = parts[i].value;
      }
      var hh = parseInt(map.hour, 10);
      if (hh === 24) hh = 0;
      var mm = parseInt(map.minute, 10);
      var ss = parseInt(map.second, 10);
      var offset = map.timeZoneName || "";
      var isDst = timeZone === "America/New_York" && offset.indexOf("-4") >= 0;
      return {
        weekday: map.weekday || "",
        dateStr: map.year + "-" + map.month + "-" + map.day,
        timeStr: String(hh).padStart(2, "0") + ":" + String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0"),
        minutes: hh * 60 + mm,
        offset: offset,
        isDst: isDst
      };
    } catch (e) {
      return {
        weekday: "",
        dateStr: "",
        timeStr: "--:--:--",
        minutes: 0,
        offset: "",
        isDst: false
      };
    }
  }

  function inferSessionState(mktId, parts, serverSessions) {
    var srv = serverSessions && serverSessions[mktId];
    var wd = parts.weekday;
    if (wd === "Sat" || wd === "Sun") return "CLOSED";
    var mins = parts.minutes;

    if (mktId === "CN") {
      if ((mins >= 570 && mins <= 690) || (mins >= 780 && mins <= 900)) return "TRADING";
      if (mins > 690 && mins < 780) return "LUNCH_BREAK";
      if (mins >= 555 && mins < 570) return "PRE";
      return "CLOSED";
    }
    if (mktId === "HK") {
      if ((mins >= 570 && mins <= 720) || (mins >= 780 && mins <= 960)) return "TRADING";
      if (mins > 720 && mins < 780) return "LUNCH_BREAK";
      if (mins >= 540 && mins < 570) return "PRE";
      return "CLOSED";
    }
    if (mktId === "US") {
      if (mins >= 570 && mins < 960) return "TRADING";
      if (mins >= 240 && mins < 570) return "PRE";
      if (mins >= 960 && mins < 1200) return "POST";
      return "CLOSED";
    }
    return (srv && srv.state) || "CLOSED";
  }

  function renderClocks(container, serverSessions) {
    if (!container) return;
    var now = new Date();
    var html = "";
    for (var i = 0; i < MARKETS.length; i++) {
      var m = MARKETS[i];
      var p = getZonedParts(now, m.tz);
      var st = inferSessionState(m.id, p, serverSessions);
      var dstTag = (m.id === "US") ? (p.isDst ? "夏令" : "冬令") : "";
      html +=
        '<div class="wb-clock-chip" title="' + U.esc(m.tz + " " + p.offset + " " + p.dateStr) + '">' +
          '<span class="wb-clock-mkt">' + U.esc(m.label) + '</span>' +
          '<span class="wb-clock-time">' + U.esc(p.timeStr) + '</span>' +
          (dstTag ? '<span class="wb-text-muted" style="font-size:10px">' + U.esc(dstTag) + '</span>' : '') +
          '<span class="wb-pill ' + U.sessionPillClass(st) + '">' + U.esc(U.sessionLabel(st)) + '</span>' +
        '</div>';
    }
    container.innerHTML = html;
  }

  var clockTimer = null;
  function start(container, getServerSessionsFn) {
    if (clockTimer) clearInterval(clockTimer);
    var tick = function () {
      var sessions = typeof getServerSessionsFn === "function" ? getServerSessionsFn() : null;
      renderClocks(container, sessions);
    };
    tick();
    clockTimer = setInterval(tick, 1000);
  }

  WB.Clock = {
    getZonedParts: getZonedParts,
    inferSessionState: inferSessionState,
    renderClocks: renderClocks,
    start: start
  };
})(typeof window !== "undefined" ? window : globalThis);
