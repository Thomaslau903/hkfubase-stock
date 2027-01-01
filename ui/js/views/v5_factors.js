/* v5_factors.js - 6-Factor Sliders, Pure Headless Recompute, Radar, Correlation Heatmap & RankIC Validation */
(function (global) {
  "use strict";
  var WB = (global.WB = global.WB || {});

  var FACTOR_KEYS = ["value", "quality", "growth", "momentum", "lowVol", "priceVol"];
  var FACTOR_LABELS = {
    value: "价值",
    quality: "质量",
    growth: "成长",
    momentum: "动量",
    lowVol: "低波",
    priceVol: "量价"
  };

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function extractClusterPair(row, key) {
    var fs = row && row.factorScore ? row.factorScore : (row || {});
    var score = null;
    var z = null;

    if (fs.clusters && fs.clusters[key] !== undefined && fs.clusters[key] !== null) {
      var entry = fs.clusters[key];
      if (typeof entry === "object") {
        if (isFiniteNum(entry.score)) score = entry.score;
        else if (isFiniteNum(entry.clusterScore)) score = entry.clusterScore;
        if (isFiniteNum(entry.z)) z = entry.z;
        else if (isFiniteNum(entry.zScore)) z = entry.zScore;
        else if (isFiniteNum(entry.clusterZ)) z = entry.clusterZ;
      } else if (isFiniteNum(entry)) {
        score = entry;
      }
    }
    if (score === null && fs.clusterScores && isFiniteNum(fs.clusterScores[key])) {
      score = fs.clusterScores[key];
    }
    if (z === null && fs.clusterZ && isFiniteNum(fs.clusterZ[key])) {
      z = fs.clusterZ[key];
    }
    if (score === null && fs.scores && isFiniteNum(fs.scores[key])) {
      score = fs.scores[key];
    }
    if (z === null && fs.zScores && isFiniteNum(fs.zScores[key])) {
      z = fs.zScores[key];
    }
    if (score === null && isFiniteNum(fs[key])) {
      score = fs[key];
    }

    if (score === null && z !== null) {
      score = Math.max(0.0, Math.min(100.0, 50.0 + (z / 3.0) * 50.0));
    }
    if (z === null && score !== null) {
      z = ((score - 50.0) / 50.0) * 3.0;
    }
    return { score: score, z: z };
  }

  function recompute(rows, weights, minCoverage) {
    var list = Array.isArray(rows) ? rows : [];
    var w = weights || { value: 20, quality: 25, growth: 20, momentum: 15, lowVol: 10, priceVol: 10 };
    var minCov = isFiniteNum(minCoverage) ? minCoverage : 0.5;

    var totalW = 0;
    var normW = {};
    for (var wi = 0; wi < FACTOR_KEYS.length; wi++) {
      var k = FACTOR_KEYS[wi];
      var val = Number(w[k]);
      normW[k] = (Number.isFinite(val) && val > 0) ? val : 0;
      totalW += normW[k];
    }

    var groups = {};
    var out = [];

    for (var i = 0; i < list.length; i++) {
      var row = list[i];
      if (!row || row.assetType === "INDEX") continue;
      var groupKey = row.assetType === "ETF" ? "ETF" : (row.market || "UNKNOWN");

      var clusterScores = {};
      var clusterZ = {};
      var activeW = 0;
      var scoreAcc = 0;
      var zAcc = 0;

      for (var fi = 0; fi < FACTOR_KEYS.length; fi++) {
        var fk = FACTOR_KEYS[fi];
        var pair = extractClusterPair(row, fk);
        clusterScores[fk] = pair.score;
        clusterZ[fk] = pair.z;
        if (normW[fk] > 0 && pair.score !== null) {
          activeW += normW[fk];
          scoreAcc += normW[fk] * pair.score;
          zAcc += normW[fk] * (pair.z !== null ? pair.z : 0);
        }
      }

      var coverage = totalW > 0 ? (activeW / totalW) : 0;
      var hasComposite = totalW > 0 && activeW > 0 && coverage >= minCov;
      var item = {
        symbol: row.symbol,
        name: row.name || row.symbol,
        market: row.market || "",
        assetType: row.assetType || "EQUITY",
        group: groupKey,
        clusterScores: clusterScores,
        clusterZ: clusterZ,
        coverage: coverage,
        coveragePct: coverage * 100.0,
        compositeScore: hasComposite ? (scoreAcc / activeW) : null,
        compositeZ: hasComposite ? (zAcc / activeW) : null,
        withinMarketPctRank: null,
        marketSampleSize: 0,
        backtestEligible: false,
        sampleWarning: null
      };

      out.push(item);
      if (!groups[groupKey]) groups[groupKey] = [];
      groups[groupKey].push(item);
    }

    var byMarket = {};
    var gKeys = Object.keys(groups);
    for (var gi = 0; gi < gKeys.length; gi++) {
      var gk = gKeys[gi];
      var members = groups[gk];
      var sampleSize = members.length;
      var eligible = gk !== "ETF" && sampleSize >= 15;
      var warning = eligible ? null : (gk === "ETF" ? "ETF_ISOLATED_DESCRIPTIVE_ONLY" : "MARKET_SAMPLE_LT_15_DESCRIPTIVE_ONLY");

      var valid = [];
      for (var mi = 0; mi < members.length; mi++) {
        members[mi].marketSampleSize = sampleSize;
        members[mi].backtestEligible = eligible;
        members[mi].sampleWarning = warning;
        if (members[mi].compositeScore !== null) valid.push(members[mi]);
      }

      var n = valid.length;
      for (var a = 0; a < n; a++) {
        if (n === 1) {
          valid[a].withinMarketPctRank = 50.0;
          continue;
        }
        var s = valid[a].compositeScore;
        var less = 0;
        var eq = 0;
        for (var b = 0; b < n; b++) {
          var o = valid[b].compositeScore;
          if (Math.abs(o - s) <= 1e-12) eq++;
          else if (o < s) less++;
        }
        valid[a].withinMarketPctRank = ((less + 0.5 * (eq - 1)) / (n - 1)) * 100.0;
      }

      members.sort(function (x, y) {
        if (x.compositeScore === null && y.compositeScore === null) return 0;
        if (x.compositeScore === null) return 1;
        if (y.compositeScore === null) return -1;
        return y.compositeScore - x.compositeScore;
      });

      byMarket[gk] = {
        group: gk,
        sampleSize: sampleSize,
        validCount: n,
        backtestEligible: eligible,
        sampleWarning: warning,
        rows: members
      };
    }

    Object.defineProperty(out, "byMarket", { value: byMarket, enumerable: false });
    return out;
  }

  WB.FactorSlider = {
    FACTOR_KEYS: FACTOR_KEYS,
    FACTOR_LABELS: FACTOR_LABELS,
    recompute: recompute
  };

  function isoWeekKey(dateStr) {
    var parts = String(dateStr || "").split("-");
    if (parts.length !== 3) return null;
    var d = new Date(Date.UTC(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2])));
    if (isNaN(d.getTime())) return null;
    var day = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - day);
    var yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    var weekNo = Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
    return d.getUTCFullYear() + "-W" + String(weekNo).padStart(2, "0");
  }

  function pearson(xs, ys) {
    var n = Math.min(xs.length, ys.length);
    if (n < 5) return null;
    var mx = 0, my = 0;
    for (var i = 0; i < n; i++) { mx += xs[i]; my += ys[i]; }
    mx /= n; my /= n;
    var num = 0, dx2 = 0, dy2 = 0;
    for (var j = 0; j < n; j++) {
      var dx = xs[j] - mx;
      var dy = ys[j] - my;
      num += dx * dy;
      dx2 += dx * dx;
      dy2 += dy * dy;
    }
    var den = Math.sqrt(dx2 * dy2);
    return den > 1e-12 ? (num / den) : null;
  }

  function computeFallbackCorrMatrix(board, rows) {
    var klines = (board && board.klines) || {};
    var syms = [];
    var names = {};
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (!r || !r.symbol || r.portfolioOnly) continue;
      var bars = klines[r.symbol];
      if (Array.isArray(bars) && bars.length >= 30) {
        syms.push(r.symbol);
        names[r.symbol] = r.name || r.symbol;
      }
    }
    if (syms.length < 2) return null;

    function buildFromMaps(retMaps, minPts, windowLabel) {
      var n = syms.length;
      var mat = [];
      var highPairs = [];
      var sampleSum = 0, pairCnt = 0;
      for (var a = 0; a < n; a++) {
        var rowArr = [];
        for (var b = 0; b < n; b++) {
          if (a === b) { rowArr.push(1.0); continue; }
          var ma = retMaps[syms[a]];
          var mb = retMaps[syms[b]];
          var xs = [], ys = [];
          var keys = Object.keys(ma);
          for (var ki = 0; ki < keys.length; ki++) {
            var kk = keys[ki];
            if (mb[kk] !== undefined) {
              xs.push(ma[kk]);
              ys.push(mb[kk]);
            }
          }
          var val = xs.length >= minPts ? pearson(xs, ys) : null;
          rowArr.push(val);
          if (b > a && val !== null) {
            sampleSum += xs.length;
            pairCnt++;
            if (Math.abs(val) >= 0.75) highPairs.push({ a: syms[a], b: syms[b], corr: val });
          }
        }
        mat.push(rowArr);
      }
      highPairs.sort(function (x, y) { return Math.abs(y.corr) - Math.abs(x.corr); });
      return {
        symbols: syms,
        names: names,
        matrix: mat,
        highPairs: highPairs,
        periods: pairCnt > 0 ? Math.round(sampleSum / pairCnt) : windowLabel,
        isClientFallback: true
      };
    }

    var weeklyMaps = {};
    var dailyMaps = {};
    for (var si = 0; si < syms.length; si++) {
      var sym = syms[si];
      var bars = klines[sym];
      // Daily last 61 bars -> 60 returns
      var dSlice = bars.slice(-61);
      var dMap = {};
      for (var d = 1; d < dSlice.length; d++) {
        if (dSlice[d - 1].close > 0 && dSlice[d].close > 0) {
          dMap[dSlice[d].date] = (dSlice[d].close / dSlice[d - 1].close) - 1.0;
        }
      }
      dailyMaps[sym] = dMap;

      // Weekly last 27 ISO weeks -> 26 returns
      var wkCloses = [];
      var wkSeen = {};
      for (var w = 0; w < bars.length; w++) {
        var wk = isoWeekKey(bars[w].date);
        if (!wk) continue;
        if (wkSeen[wk] === undefined) {
          wkSeen[wk] = wkCloses.length;
          wkCloses.push({ wk: wk, close: bars[w].close });
        } else {
          wkCloses[wkSeen[wk]].close = bars[w].close;
        }
      }
      var wSlice = wkCloses.slice(-27);
      var wMap = {};
      for (var wi = 1; wi < wSlice.length; wi++) {
        if (wSlice[wi - 1].close > 0 && wSlice[wi].close > 0) {
          wMap[wSlice[wi].wk] = (wSlice[wi].close / wSlice[wi - 1].close) - 1.0;
        }
      }
      weeklyMaps[sym] = wMap;
    }

    return {
      weekly26: buildFromMaps(weeklyMaps, 10, 26),
      daily60: buildFromMaps(dailyMaps, 20, 60),
      isClientFallback: true
    };
  }

  function renderRankIcCard(rankIcObj, U) {
    var pvFactors = [
      { key: "momentum", label: "动量因子 (Momentum)", desc: "20D / 60D 动量收益排序" },
      { key: "lowVol", label: "低波因子 (LowVol)", desc: "HV20 / HV60 反向波动排序" },
      { key: "priceVol", label: "量价因子 (PriceVol)", desc: "OBV 斜率 / CMF / 量价背离" }
    ];

    var srcMap = null;
    if (rankIcObj && typeof rankIcObj === "object") {
      srcMap = rankIcObj.categories || rankIcObj.factors || rankIcObj.byFactor || rankIcObj.metrics || rankIcObj;
    }

    var globalSuff = rankIcObj && typeof rankIcObj === "object"
      ? (rankIcObj.isStatisticallySignificant !== undefined ? rankIcObj.isStatisticallySignificant
        : (rankIcObj.sampleSufficient !== undefined ? rankIcObj.sampleSufficient
          : (rankIcObj.isSufficient !== undefined ? rankIcObj.isSufficient : null)))
      : null;
    var horizon = rankIcObj && (rankIcObj.periodDays || rankIcObj.horizonDays || rankIcObj.forwardDays || rankIcObj.horizon);
    var globalWarn = rankIcObj && (rankIcObj.excludedReason || rankIcObj.warning || rankIcObj.note || rankIcObj.message || null);

    var headerBadge = "";
    if (globalSuff === true) {
      headerBadge = '<span class="wb-pill wb-pill-live">样本充足 · 检验有效</span>';
    } else if (globalSuff === false) {
      headerBadge = '<span class="wb-pill wb-pill-amber">样本偏少 (N&lt;15) · 仅供参考</span>';
    } else {
      headerBadge = '<span class="wb-pill wb-pill-muted">等待后端 v2.1 RankIC 数据</span>';
    }

    var tilesHtml = pvFactors.map(function (pf) {
      var entry = srcMap && typeof srcMap === "object" ? srcMap[pf.key] : null;
      var meanIc = entry ? U.toNum(entry.meanRankIC !== undefined ? entry.meanRankIC : (entry.meanRankIc !== undefined ? entry.meanRankIc : (entry.meanIc !== undefined ? entry.meanIc : (entry.rankIcMean !== undefined ? entry.rankIcMean : entry.icMean)))) : null;
      var icir = entry ? U.toNum(entry.icir !== undefined ? entry.icir : (entry.rankIcir !== undefined ? entry.rankIcir : entry.icIr)) : null;
      var rawWin = entry ? U.toNum(entry.winRatePct !== undefined ? entry.winRatePct : (entry.positiveRatePct !== undefined ? entry.positiveRatePct : (entry.hitRatePct !== undefined ? entry.hitRatePct : entry.winRate))) : null;
      var winPct = rawWin;
      if (winPct !== null && entry && entry.winRate !== undefined && entry.winRatePct === undefined && Math.abs(winPct) <= 1.0) {
        winPct = winPct * 100.0;
      }
      var periods = entry ? (entry.periodsCount || entry.periods || entry.nPeriods || entry.numPeriods || entry.samplePeriods || entry.count || null) : null;
      var sampleSz = entry ? (entry.avgSampleSize || entry.crossSectionSize || null) : null;
      var itemSuff = entry && entry.isStatisticallySignificant !== undefined ? entry.isStatisticallySignificant
        : (entry && entry.sampleSufficient !== undefined ? entry.sampleSufficient
          : (entry && entry.isSufficient !== undefined ? entry.isSufficient : globalSuff));

      var icCls = meanIc !== null ? (meanIc >= 0.03 ? "wb-text-green" : (meanIc <= -0.03 ? "wb-text-red" : "")) : "wb-text-muted";
      var icirCls = icir !== null ? (Math.abs(icir) >= 0.5 ? "wb-text-accent" : "") : "wb-text-muted";

      return '<div class="wb-ic-tile">' +
        '<div class="wb-ic-head">' +
          '<div><strong>' + U.esc(pf.label) + '</strong><div class="wb-text-muted" style="font-size:10.5px">' + U.esc((entry && entry.definition) || pf.desc) + '</div></div>' +
          '<span class="wb-pill ' + (itemSuff === true ? "wb-pill-live" : (itemSuff === false ? "wb-pill-amber" : "wb-pill-muted")) + '">' +
            (itemSuff === true ? "样本充足" : (itemSuff === false ? "参考值" : "暂无样本")) +
          '</span>' +
        '</div>' +
        '<div class="wb-ic-metrics">' +
          '<div class="wb-ic-metric"><div class="wb-ic-metric-k">均值 RankIC</div><div class="wb-ic-metric-v wb-num ' + icCls + '">' + (meanIc !== null ? (meanIc >= 0 ? "+" : "") + meanIc.toFixed(3) : "—") + '</div></div>' +
          '<div class="wb-ic-metric"><div class="wb-ic-metric-k">ICIR</div><div class="wb-ic-metric-v wb-num ' + icirCls + '">' + (icir !== null ? icir.toFixed(2) : "—") + '</div></div>' +
          '<div class="wb-ic-metric"><div class="wb-ic-metric-k">IC 胜率</div><div class="wb-ic-metric-v wb-num">' + (winPct !== null ? winPct.toFixed(1) + "%" : "—") + '</div></div>' +
        '</div>' +
        '<div class="wb-text-muted wb-num" style="font-size:10.5px;margin-top:6px">' +
          '无重叠期数: ' + (periods !== null ? U.esc(String(periods)) : "—") +
          (sampleSz !== null ? (' · 均值截面: ' + U.esc(Number(sampleSz).toFixed(1)) + ' 只') : '') +
        '</div>' +
      '</div>';
    }).join("");

    return '<div class="wb-card" style="margin-top:14px">' +
      '<div class="wb-card-header">' +
        '<h3 class="wb-card-title">纯量价因子无重叠 Spearman RankIC / ICIR 有效性检验</h3>' +
        '<div class="wb-chip-group">' +
          (horizon ? '<span class="wb-pill wb-pill-muted wb-num">前瞻窗口: ' + U.esc(String(horizon)) + 'D (无重叠)</span>' : '<span class="wb-pill wb-pill-muted">无重叠前瞻检验</span>') +
          headerBadge +
        '</div>' +
      '</div>' +
      '<div class="wb-ic-grid">' + tilesHtml + '</div>' +
      '<div class="wb-text-sec" style="font-size:11.5px;margin-top:10px">' +
        (globalWarn
          ? '<span>📌 ' + U.esc(String(globalWarn)) + '</span>'
          : '<span>📌 说明：为避免财报发布滞后引入前视偏差，仅对纯量价三因子（动量 / 低波 / 量价）在无重叠前瞻区间上计算横截面 Spearman RankIC 与 ICIR；建议单市场截面样本 ≥ 15 只且期数 ≥ 12 期时再采信显著性。</span>') +
      '</div>' +
    '</div>';
  }

  function render(container, st) {
    var U = WB.Utils;
    var A = WB.Adapter;
    var board = st.board || {};
    var ui = st.ui;
    var rows = A.getRows(board).filter(function (r) { return r && r.assetType !== "INDEX"; });
    var recomputed = recompute(rows, ui.factorWeights);
    var byMarket = recomputed.byMarket || {};

    var filtered = recomputed.filter(function (it) {
      if (ui.factorMarket === "ALL") return true;
      return it.group === ui.factorMarket;
    });
    filtered.sort(function (a, b) {
      if (a.compositeScore === null && b.compositeScore === null) return 0;
      if (a.compositeScore === null) return 1;
      if (b.compositeScore === null) return -1;
      return b.compositeScore - a.compositeScore;
    });

    var selSym = ui.factorSelectedSymbol || (filtered[0] && filtered[0].symbol) || (recomputed[0] && recomputed[0].symbol);
    var selItem = null;
    for (var s = 0; s < recomputed.length; s++) {
      if (recomputed[s].symbol === selSym) { selItem = recomputed[s]; break; }
    }
    if (!selItem && filtered.length > 0) selItem = filtered[0];

    var totalWeight = FACTOR_KEYS.reduce(function (acc, k) { return acc + Number(ui.factorWeights[k] || 0); }, 0);
    var activeGroupMeta = ui.factorMarket !== "ALL" ? byMarket[ui.factorMarket] : null;
    var anyEligible = Object.keys(byMarket).some(function (k) { return byMarket[k].backtestEligible; });

    var html =
      '<div class="wb-card" style="margin-bottom:14px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">6 维因子动态权重滑杆（实时市场内重算 &amp; 有效覆盖 &lt;50% 自动置空）</h3>' +
          '<div class="wb-chip-group">' +
            '<span class="wb-pill wb-pill-accent wb-num">总权重: ' + totalWeight + '</span>' +
            '<button type="button" class="wb-btn wb-btn-sm" id="wb-fw-reset">恢复默认</button>' +
            (WB.State.isServerMode() ? '<button type="button" class="wb-btn wb-btn-sm wb-btn-accent" id="wb-fw-save">保存到配置</button>' : '') +
          '</div>' +
        '</div>' +
        '<div class="wb-slider-grid">' +
          FACTOR_KEYS.map(function (k) {
            var val = Number(ui.factorWeights[k] || 0);
            var pct = totalWeight > 0 ? ((val / totalWeight) * 100).toFixed(0) : "0";
            return '<div class="wb-slider-item">' +
              '<div class="wb-slider-head"><span><strong>' + U.esc(FACTOR_LABELS[k]) + '</strong> (' + k + ')</span><span class="wb-num">' + val + ' (' + pct + '%)</span></div>' +
              '<input type="range" min="0" max="50" step="1" data-fw="' + k + '" value="' + val + '">' +
            '</div>';
          }).join("") +
        '</div>' +
      '</div>';

    var gateText = "";
    if (activeGroupMeta && !activeGroupMeta.backtestEligible) {
      gateText = "当前分组 [" + activeGroupMeta.group + "] 有效样本量为 " + activeGroupMeta.sampleSize + " 只（小于 15 只门禁或 ETF 独立分组），因子历史回测曲线已强制锁定不绘制，仅提供横截面描述性打分，防止小样本过拟合。";
    } else if (!anyEligible) {
      var counts = Object.keys(byMarket).map(function (k) { return k + ":" + byMarket[k].sampleSize + "只"; }).join(" / ");
      gateText = "当前各市场自选样本量均不足 15 只（" + counts + "），因子历史回测曲线已按契约门禁强制锁定不绘制，仅展示市场内横截面打分与中位秩百分位。";
    }
    if (gateText) {
      html += '<div class="wb-alert-banner wb-banner-gate" style="margin-bottom:14px"><span class="wb-banner-icon">🔒</span><div><strong>小样本防过拟合门禁 (marketSampleSize &lt; 15)：</strong>' + U.esc(gateText) + '</div></div>';
    }

    html +=
      '<div class="wb-grid-2-wide">' +
        '<div class="wb-card">' +
          '<div class="wb-card-header">' +
            '<h3 class="wb-card-title">分市场多因子评分榜（ETF 严格独立分组）</h3>' +
            '<div class="wb-chip-group">' +
              ['ALL', 'CN', 'HK', 'US', 'ETF'].map(function (g) {
                var cnt = g === "ALL" ? recomputed.length : (byMarket[g] ? byMarket[g].sampleSize : 0);
                return '<button type="button" class="wb-chip' + (ui.factorMarket === g ? " active" : "") + '" data-fac-grp="' + g + '">' + (g === "ALL" ? "全部" : g) + ' (' + cnt + ')</button>';
              }).join("") +
            '</div>' +
          '</div>' +
          '<div class="wb-table-wrap"><table class="wb-table"><thead><tr>' +
            '<th class="wb-left wb-sticky-col">标的</th>' +
            '<th class="wb-center">分组</th>' +
            '<th>综合分</th>' +
            '<th>市场内百分位</th>' +
            '<th>覆盖度</th>' +
            '<th>价值</th>' +
            '<th>质量</th>' +
            '<th>成长</th>' +
            '<th>动量</th>' +
            '<th>低波</th>' +
            '<th>量价</th>' +
          '</tr></thead><tbody>' +
          filtered.map(function (it) {
            return '<tr class="wb-row-click" data-fac-pick="' + U.esc(it.symbol) + '">' +
              '<td class="wb-left wb-sticky-col"><div class="wb-sym-cell"><div class="wb-sym-top"><span class="wb-sym-name">' + U.esc(it.name) + '</span></div><div class="wb-sym-code wb-num">' + U.esc(it.symbol) + '</div></div></td>' +
              '<td class="wb-center"><span class="wb-pill ' + (it.group === "ETF" ? "wb-pill-amber" : U.marketBadgeClass(it.market)) + '">' + U.esc(it.group) + '</span></td>' +
              '<td class="wb-num"><strong>' + (it.compositeScore !== null ? it.compositeScore.toFixed(1) : '<span class="wb-text-muted">—</span>') + '</strong></td>' +
              '<td class="wb-num">' + (it.withinMarketPctRank !== null ? ('P' + Math.round(it.withinMarketPctRank)) : "—") + '</td>' +
              '<td class="wb-num ' + (it.coverage < 0.5 ? "wb-text-amber" : "") + '">' + Math.round(it.coveragePct) + '%</td>' +
              FACTOR_KEYS.map(function (fk) {
                var sc = it.clusterScores[fk];
                return '<td class="wb-num">' + (sc !== null ? sc.toFixed(0) : "—") + '</td>';
              }).join("") +
            '</tr>';
          }).join("") +
          '</tbody></table></div>' +
        '</div>' +
        '<div class="wb-card">' +
          '<div class="wb-card-header"><h3 class="wb-card-title">六维因子雷达 · ' + U.esc(selItem ? (selItem.name + " (" + selItem.symbol + ")") : "—") + '</h3></div>' +
          '<div class="wb-canvas-wrap" style="height:280px"><canvas id="wb-factor-radar"></canvas></div>' +
          (selItem ? (
            '<div class="wb-ind-grid" style="margin-top:10px">' +
              '<div class="wb-ind-tile"><div class="wb-ind-name">综合得分</div><div class="wb-ind-val wb-num">' + (selItem.compositeScore !== null ? selItem.compositeScore.toFixed(2) : "—") + '</div></div>' +
              '<div class="wb-ind-tile"><div class="wb-ind-name">市场内百分位</div><div class="wb-ind-val wb-num">' + (selItem.withinMarketPctRank !== null ? selItem.withinMarketPctRank.toFixed(1) + "%" : "—") + '</div></div>' +
              '<div class="wb-ind-tile"><div class="wb-ind-name">同组样本量</div><div class="wb-ind-val wb-num">' + selItem.marketSampleSize + ' 只</div></div>' +
              '<div class="wb-ind-tile"><div class="wb-ind-name">回测门禁</div><div class="wb-ind-val">' + (selItem.backtestEligible ? '<span class="wb-text-green">已达标</span>' : '<span class="wb-text-amber">锁定(&lt;15)</span>') + '</div></div>' +
            '</div>'
          ) : '') +
        '</div>' +
      '</div>';

    // Card 1 (v2.1): Cross-Market Correlation Matrix Heatmap (weekly26 primary / daily60 secondary)
    var corrMode = ui.corrMode === "daily60" ? "daily60" : "weekly26";
    html +=
      '<div class="wb-card" style="margin-top:14px">' +
        '<div class="wb-card-header">' +
          '<h3 class="wb-card-title">跨市场相关性热力图（消除跨时区伪分散）</h3>' +
          '<div class="wb-chip-group">' +
            '<button type="button" class="wb-chip' + (corrMode === "weekly26" ? " active" : "") + '" data-corr-mode="weekly26">weekly26 周频主矩阵</button>' +
            '<button type="button" class="wb-chip' + (corrMode === "daily60" ? " active" : "") + '" data-corr-mode="daily60">daily60 日频辅矩阵</button>' +
          '</div>' +
        '</div>' +
        '<div id="wb-corr-heatmap"></div>' +
      '</div>';

    // Card 2 (v2.1): Pure Price-Volume Factor Non-Overlapping Spearman RankIC / ICIR Validation
    var rankIcObj = A.getRankIc(board);
    html += renderRankIcCard(rankIcObj, U);

    container.innerHTML = html;

    // Render Radar Chart
    var radarCanvas = container.querySelector("#wb-factor-radar");
    if (radarCanvas && selItem) {
      WB.Charts.drawRadarChart(
        radarCanvas,
        FACTOR_KEYS.map(function (k) { return FACTOR_LABELS[k]; }),
        FACTOR_KEYS.map(function (k) { return selItem.clusterScores[k]; }),
        { theme: ui.theme }
      );
    }

    // Render Correlation Heatmap (prefer backend v2.1 corrMatrix; graceful client fallback from klines)
    var hmEl = container.querySelector("#wb-corr-heatmap");
    if (hmEl && WB.Charts && typeof WB.Charts.renderCorrHeatmap === "function") {
      var backendCorr = A.getCorrMatrix(board);
      var corrData = backendCorr || computeFallbackCorrMatrix(board, rows);
      var rowNames = {};
      for (var ri = 0; ri < rows.length; ri++) {
        if (rows[ri] && rows[ri].symbol) rowNames[rows[ri].symbol] = rows[ri].name || rows[ri].symbol;
      }
      WB.Charts.renderCorrHeatmap(hmEl, corrData, corrMode, { theme: ui.theme, rowNames: rowNames });
    }

    container.querySelectorAll("input[data-fw]").forEach(function (inp) {
      inp.addEventListener("input", function () {
        var nextW = Object.assign({}, ui.factorWeights);
        nextW[inp.getAttribute("data-fw")] = Number(inp.value);
        WB.State.setUi({ factorWeights: nextW });
      });
    });

    var resetBtn = container.querySelector("#wb-fw-reset");
    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        WB.State.setUi({ factorWeights: { value: 20, quality: 25, growth: 20, momentum: 15, lowVol: 10, priceVol: 10 } });
      });
    }

    var saveBtn = container.querySelector("#wb-fw-save");
    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        var cfg = JSON.parse(JSON.stringify((st.config && st.config.settings) || { schemaVersion: 2 }));
        cfg.factorWeights = Object.assign({}, ui.factorWeights);
        WB.State.apiPost("/api/config/settings", cfg).then(function (resp) {
          if (resp && resp.board) {
            st.board = resp.board;
            if (resp.config) st.config = Object.assign({}, st.config, resp.config);
            WB.State.emit("board");
          }
          WB.State.showToast("因子权重已保存到 settings.json", "ok");
        }).catch(function (err) {
          WB.State.showToast("保存失败: " + err.message, "err");
        });
      });
    }

    container.querySelectorAll("[data-fac-grp]").forEach(function (btn) {
      btn.addEventListener("click", function () { WB.State.setUi({ factorMarket: btn.getAttribute("data-fac-grp") }); });
    });

    container.querySelectorAll("tr[data-fac-pick]").forEach(function (tr) {
      tr.addEventListener("click", function () { WB.State.setUi({ factorSelectedSymbol: tr.getAttribute("data-fac-pick") }); });
    });
  }

  function switchCorrMode(mode) {
    var st = WB.State.getState();
    var nextMode = mode === "daily60" ? "daily60" : "weekly26";
    st.ui.corrMode = nextMode;
    var main = typeof document !== "undefined" ? document.getElementById("wb-main") : null;
    if (!main) return;
    main.querySelectorAll("[data-corr-mode]").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-corr-mode") === nextMode);
    });
    var hmBox = main.querySelector("#wb-corr-heatmap");
    if (hmBox && WB.Charts && typeof WB.Charts.renderCorrHeatmap === "function") {
      var A = WB.Adapter;
      var board = st.board || {};
      var rows = A.getRows(board).filter(function (r) { return r && r.assetType !== "INDEX"; });
      var bc = A.getCorrMatrix(board);
      var cd = bc || computeFallbackCorrMatrix(board, rows);
      var rn = {};
      for (var j = 0; j < rows.length; j++) {
        if (rows[j] && rows[j].symbol) rn[rows[j].symbol] = rows[j].name || rows[j].symbol;
      }
      WB.Charts.renderCorrHeatmap(hmBox, cd, nextMode, { theme: st.ui.theme, rowNames: rn });
    }
  }

  WB.Views = WB.Views || {};
  WB.Views.factors = { render: render, switchCorrMode: switchCorrMode };
})(typeof window !== "undefined" ? window : globalThis);
