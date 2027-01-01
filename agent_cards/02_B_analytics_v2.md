# Agent B · 量化计算与因子层任务卡 v2（Owner：SIMON）

> 必读只读输入：`h:\STOCK AN\contracts\contracts_v2.md`
> 独占文件：`analytics.py`、`tests/test_analytics_v2.py`、`tests/fixtures/*.json`、`contracts/indicator_contract_v2.json`、`contracts/factor_contract_v2.json`、`contracts/dca_algorithm_spec.json`、`contracts/alert_rule_spec.json`
> 严禁修改其他 Owner 文件；100% 纯 Python 标准库纯函数（零网络请求、零写盘）。

## 核心交付要求（Phase 1）
1. 冻结 4 份计算契约 JSON。
2. 实现 `analytics.py` 双入口：`enrich_full(board, portfolio, alerts, alert_state, settings, compute_profile="phase1_core")` 与 `enrich_quotes_fast(quotes_bundle, prev_board, portfolio, alerts, alert_state, settings)`（50 股 <30ms）。
3. 实现 26 Core 技术指标（Wilder RMA RSI(6/12/14/24) & ATR(14) & DMI/ADX(14)、KDJ(9,3,3)、MACD(12,26,9)、BOLL(20,2) 双 `bollProfile`、VWAP 复权空间一致、周线重采样、4 维透明 `techSummary`）+ 每股 ~160B 马尔可夫 `chartSeedState`（消除 250 根裁剪截断误差至 `<1e-12`）。
4. 实现 28 Tier-A 跨市场基本面衍生指标（CN/HK/US TTM、`reportCurrency->tradeCurrency` 折算、ADR 总市值防折股、金融/REIT/ETF 豁免、负基数成长标记）与复权质量告警矩阵。
5. 实现 6 大因子簇（`value|quality|growth|momentum|lowVol|priceVol`）分市场 MAD+Z-Score+`withinMarketPctRank`，锁死 `marketSampleSize < 15 => backtestEligible=False`。
6. 实现多市场智能 ETF 定投（普通/均线偏离/回撤加码/Lump-Sum、UTC 整数天 XIRR、TWRR、双口径最大回撤、Sharpe/Calmar）、跨币种持仓诊断（正盘计价 + `extendedHoursOverlay` + `prevMatrix` 当日汇兑拆解 + 集中度）及 5 维防抖 `AlertEvaluator`（`ruleId::symbol` 复合键隔离 `*` 通配符、`rsi_gte/rsi_lte` 参数化、`needsFullRefresh` 4 幂等条件）。
7. 产出 4 份精准黄金测试向量 JSON 与 `tests/test_analytics_v2.py` 全绿通过。
