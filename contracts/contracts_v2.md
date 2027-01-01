# A/港/美三市场免费投研盯盘系统 · 冻结契约 v2（四 Agent 共同只读输入）

> **契约版本**：`2.0`（历经 3 轮 RSI 递进优化与 04 QA Gate 终审冻结，`P0 = 0`）  
> **运行环境**：Windows 本地 `h:\STOCK AN` · Python 3.11+（本机已验证 Python 3.13.16，核心 100% 纯标准库、零第三方依赖、零付费 API/Key）  
> **绝对红线**：严禁跨 Owner 修改他人文件；所有字段名、枚举值、单位与函数签名必须 100% 字面对齐本契约。

---

## 1. 全栈统一字面字典（零偏差锁定）

| 维度 | 锁定规范 | 禁止 / 说明 |
|---|---|---|
| **主主键字段名** | 全部配置、Row、API 参数与返回值统一用 **`symbol`** | 废止 `code`（`Row` 仅留可选 `inputCode`） |
| **Canonical Symbol** | **`{EXCHANGE}:{CODE}`**：`SH:600519`, `SZ:000001`, `SZ:300750`, `BJ:835185`, `HK:00700`, `HK:02800`, `US:AAPL`, `US:BABA`, `US:SPY`, `US:QQQ`, `US:BRK.B` | 入口兼容 v1 别名（`sh600519`/`hk700`/`0700.HK`/`usAAPL`/`AAPL.US`）自动规范化 |
| **5 大默认基准** | `IDX:SH000300`, `IDX:HKHSI`, `IDX:HKHSTECH`, `IDX:USSPX`, `IDX:USNDX` | 无下划线（禁 `IDX:US_SPX`）；可在 `watchlist.json` 追加如 `IDX:SZ399006` |
| **`assetType`** | `"EQUITY" \| "ETF" \| "ADR" \| "REIT" \| "INDEX"` | 废止 `"STOCK"` |
| **`sectorType`** | `"NON_FINANCIAL" \| "BANK" \| "INSURANCE" \| "BROKER" \| "REIT"` | 用于金融/REIT 豁免 |
| **`boardType`** | `"MAIN" \| "GEM" \| "STAR" \| "BSE" \| "HK_MAIN" \| "US_REGULAR" \| "INDEX"` | A 股涨跌停规则：`MAIN` 10%(ST 5%), `GEM`/`STAR` 20%, `BSE` 30% |
| **单位铁律** | 金额/市值/财报=**原币元**；成交量=**股**（A股手 `×100`）；比率/涨跌幅=**百分点数值**（无 `%`） | 空值严格为 **`null`**（禁止 `""` / `0` / `"—"` / `NaN` / `Infinity`） |
| **复权口径字段** | `klineMeta.adjustMethod`: `"qfq_geometric" \| "qfq_raw" \| "hfq" \| "unadjusted"` | 废止 `adjustType`；主源为 `fqt=2` 等比归一化 `qfq_geometric` |
| **报价与盘前盘后** | 正盘主价 **`quote.price`**；盘前盘后 **`quote.extendedHours: {session:"PRE"\|"POST", price, change, pct, time, source} \| null`** | 废止扁平 `extPrice` 与 `regularPrice` |
| **财报币种字段** | **`fundamentals.reportCurrency`** + **`fundamentals.currencyMismatchWithQuote: bool`** | 废止 `fundamentals.currency` |
| **布林带口径** | `settings.bollProfile`: `"population"`（默认，`ddof=0`，TV/TA-Lib/v1）\| `"sample"`（`ddof=1`，东财/通达信） | 前后端一致 |
| **6 大因子簇键名** | **`value \| quality \| growth \| momentum \| lowVol \| priceVol`** | 废止 `flow` |
| **进程内 K 线键名** | `board["klines"][symbol]` 元素：`{date, open, close, high, low, volume, amount, turnover}` | 磁盘分片 `cache/klines/{safe_symbol}.json` 存原始 `fqt=2` 紧凑数组 |

---

## 2. 免费零 Key 数据源白名单矩阵（Owner：OLIVA / Agent A）

| 数据域 | L1 主源 | L2 备源 | L3 降级 & 硬规则 |
|---|---|---|---|
| **实时行情（批量优先）** | 东财批量 `https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&secids=...&fields=f2,f3,f4,f5,f6,f8,f9,f10,f12,f13,f14,f15,f16,f17,f18,f20,f21,f23,f100,f148,f292`（每批 `<=30`） | 腾讯批量 `https://qt.gtimg.cn/q=...`（每批 `<=40`，GBK 解码） | 东财单股补拉 `push2.eastmoney.com/api/qt/stock/get` / Yahoo v8 Meta / 本地缓存（仅 `allow_cache=True` 且标 `isStale=true`） |
| **US 盘前/盘后** | Yahoo v8 `https://query1.finance.yahoo.com/v8/finance/chart/{sym}?includePrePost=true&interval=1m&range=1d`（仅 US 非正盘按需） | 东财扩展分时 `push2.eastmoney.com/api/qt/stock/trends2/get` | `extendedHours: null`（遇 429/超时立即本轮熔断，不阻塞主流程） |
| **长历史日K（5~10年）** | 东财 `https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&klt=101&fqt=2&beg={beg}&end=20500101&lmt=10000&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f59,f61`（指数用 `fqt=0`）；内存 4 级安全锚点缩放为 `qfq_geometric` | HK/US：Yahoo v8（`adjclose/close` 等比前复权）<br>短周期：腾讯 `newfqkline` / `usfqkline`（须验 `min(low)>0`） | CN：新浪不复权；US/HK：Stooq（诚实标 `adjustMethod="unadjusted"`） |
| **多期历史财报（12~20期）** | CN：`datacenter-web.eastmoney.com/api/data/v1/get` 融合 `RPT_LICO_FN_CPD` + `RPT_F10_FINANCE_MAINFINADATA`<br>HK：`RPT_HKF10_FN_MAININDICATOR`<br>US：`RPT_USF10_FN_GMAININDICATOR` | **US 备源（含美股金融股自动切入）**：SEC EDGAR `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json`（`gzip` + **内存裁剪仅留 ~25 core XBRL tags，落盘 `<50KB`**，TTL 30 天） | 缺失严格 `null`；必带 `noticeDate`, `reportCurrency`, `currencyMismatchWithQuote`, `periodType`, `isCumulative`, `accountingStandard` |
| **官方公告 & 行业元** | CN：巨潮 `POST https://www.cninfo.com.cn/new/hisAnnouncement/query`（去 `<em>`）<br>HK：披露易 `www1.hkexnews.hk/search/prefix.do` → `titleSearchServlet.do`<br>US：SEC `data.sec.gov/submissions/CIK{cik10}.json`（同步提 `sic` 与 `8-K items`） | CN 东财 `np-anotice-stock.eastmoney.com`；HK/US 本地缓存 | 统一 4 分类 `category`: `"EARNINGS" \| "DIVIDEND_BUYBACK" \| "CORPORATE_ACTION" \| "OTHER"` + `titleZh`；SEC 强制合规 `User-Agent` + `<=5 req/s` |
| **汇率快照 & 10年历史** | Frankfurter `https://api.frankfurter.dev/v1/{start}..{end}?base=USD&symbols=CNY,HKD`（次备 `api.frankfurter.app`） | `https://open.er-api.com/v6/latest/USD` + 东财外汇 `push2his`（`133.USDCNH`, `119.USDHKD`） | 从 `fxHistory` 严格选 `date < asOfDate` 末点零请求派生 `fxRates.prevMatrix` & `prevDate` |
| **港股每手 & 路由表** | 东财 `RPT_HKF10_INFO_SECURITYINFO`（`TRADE_UNIT`）+ 美股 `105/106/107` 零 Token 探测 + SEC `company_tickers.json` | `cache/symbol_registry.json`（TTL 30 天） | 缓存文件名统一加市场前缀（如 `US__PRN.json`），免疫 Windows 保留字 |

---

## 3. 跨层数据结构精确约定

### 3.1 顶层 `board`（`data_layer.fetch_all` 产出，`analytics.enrich_full` 富化）
```jsonc
{
  "schemaVersion": "2.0",
  "meta": {
    "generatedAtUtc": "2027-01-01T02:30:00Z",
    "generatedAtLocal": "2027-01-01 10:30:00+08:00",
    "elapsedMs": 1200,
    "allowCache": true,
    "redacted": false,
    "klineWindowTruncated": false,
    "warnings": [],
    "sessions": {
      "CN": { "tz": "Asia/Shanghai", "utcOffset": "+08:00", "isDst": false, "localDate": "2027-01-01", "asOfLocal": "2027-01-01 10:30:00", "state": "CLOSED", "elapsedMinutes": 0, "totalSessionMinutes": 240 },
      "HK": { "tz": "Asia/Hong_Kong", "utcOffset": "+08:00", "isDst": false, "localDate": "2027-01-01", "asOfLocal": "2027-01-01 10:30:00", "state": "CLOSED", "elapsedMinutes": 0, "totalSessionMinutes": 330 },
      "US": { "tz": "America/New_York", "utcOffset": "-05:00", "isDst": false, "localDate": "2026-12-31", "asOfLocal": "2026-12-31 21:30:00", "state": "CLOSED", "elapsedMinutes": 390, "totalSessionMinutes": 390 }
    },
    "health": { "totalSymbols": 10, "quoteOk": 10, "klineOk": 10, "degradedSymbols": [], "failedTasks": [] }
  },
  "fxRates": {
    "base": "USD", "asOfDate": "2026-12-31", "prevDate": "2026-12-30",
    "source": "frankfurter", "isStale": false,
    "matrix":     { "USD": {"USD":1.0,"CNY":7.2,"HKD":7.8}, "CNY": {...}, "HKD": {...} },
    "prevMatrix": { "USD": {"USD":1.0,"CNY":7.19,"HKD":7.8}, "CNY": {...}, "HKD": {...} }
  },
  "fxHistory": {
    "source": "frankfurter", "base": "USD", "startDate": "2017-01-01", "endDate": "2026-12-31", "isStale": false,
    "series": [ { "date": "2026-12-31", "USD_CNY": 7.2, "USD_HKD": 7.8, "HKD_CNY": 0.923 } ]
  },
  "groups": ["核心蓝筹", "港股科技", "美股核心", "全球ETF"],
  "benchmarks": {
    "IDX:SH000300": { "symbol": "IDX:SH000300", "name": "沪深300", "market": "CN", "currency": "CNY", "quote": {}, "klineMeta": {}, "status": "ok" }
  },
  "rows": [ /* Row[] */ ],
  "klines": { "SH:600519": [ { "date": "2026-12-31", "open": 1500.0, "close": 1520.0, "high": 1530.0, "low": 1495.0, "volume": 2000000, "amount": 3040000000.0, "turnover": 0.16 } ] },
  "dca": { "defaultSymbol": "SH:510300", "candidates": ["SH:510300","HK:02800","US:QQQ","US:SPY"], "snapshots": {}, "series": {} },
  "portfolio": null,          // B 填充跨币种持仓汇总、明细、敞口、HHI、集中度与 extendedHoursOverlay
  "factors": null,            // B 填充市场内 6 因子标准化评分、百分位与样本门禁信息
  "alerts": { "activeAlerts": [], "newlyTriggered": [], "recentHistory": [] },
  "calendarEvents": [],       // Phase 2 槽位
  "sources": { "quote": "...", "kline": "...", "fundamental": "...", "announcement": "...", "fx": "...", "calendar": "phase2_pending" }
}
```

### 3.2 `Row` 核心字段
```jsonc
{
  "symbol": "HK:00700",
  "inputCode": "hk00700",
  "name": "腾讯控股",
  "group": "港股科技",
  "market": "HK",
  "exchange": "HKEX",
  "assetType": "EQUITY",          // "EQUITY"|"ETF"|"ADR"|"REIT"|"INDEX"
  "sectorType": "NON_FINANCIAL",  // "NON_FINANCIAL"|"BANK"|"INSURANCE"|"BROKER"|"REIT"
  "industry": "互联网服务",
  "boardType": "HK_MAIN",
  "isST": false,
  "isADR": false,
  "priceLimitPct": null,
  "currency": "HKD",
  "benchmarkSymbol": "IDX:HKHSI",
  "portfolioOnly": false,
  "tags": [],
  "quote": {
    "price": 420.0, "prevClose": 415.0, "open": 416.0, "high": 422.0, "low": 414.0,
    "change": 5.0, "pct": 1.20, "volume": 12000000, "amount": 5040000000.0,
    "currency": "HKD", "boardLot": 100, "turnover": 0.13, "volRatio": 1.05,
    "peTtm": 22.5, "peType": "TTM", "pb": 4.2, "totalCap": 3900000000000.0, "floatCap": null,
    "quoteTime": "2026-12-31 16:00:00", "marketState": "CLOSED",
    "extendedHours": null,
    "source": "eastmoney", "status": "ok", "isStale": false
  },
  "klineMeta": {
    "source": "eastmoney", "adjustMethod": "qfq_geometric", "count": 1250,
    "startDate": "2021-12-31", "endDate": "2026-12-31",
    "lastBarComplete": true, "isShortHistory": false,
    "qualityWarning": null, "status": "ok", "isStale": false
  },
  "etfMeta": null,                // 仅 ETF 填充: { "aum": number|null, "trackingIndex": string|null, "iopv": null, "premiumDiscountPct": null, "expenseRatio": null, "dividendYieldTtm": null }
  "indicators": null,             // B 填充 (Core 26 + techSummary + live metrics)
  "chartSeedState": null,         // B 填充 (~160B 供前端 250 根裁剪零误差递推)
  "fundamentalMetrics": null,     // B 填充 (Tier-A 28 衍生指标 + dynamic valuation + 豁免状态)
  "factorScore": null,            // B 填充 (6 维 withinMarketZ / pctRank + coverage + sample gate)
  "fundamentals": {               // A 填充原始多期财报包
    "status": "ok", "source": "eastmoney_hk_f10", "reason": null,
    "accountingStandard": "IFRS", "reportCurrency": "CNY", "currencyMismatchWithQuote": true,
    "latest": { /* FinancialPeriod */ }, "history": [ /* 12~20 periods */ ]
  },
  "announcements": {              // A 填充官方公告包
    "status": "ok", "source": "hkexnews",
    "items": [ { "id": "...", "title": "...", "titleZh": "...", "category": "EARNINGS", "formType": "ANNUAL", "date": "2026-08-14", "url": "https://...", "docFormat": "PDF", "lang": "ZH" } ]
  }
}
```

---

## 4. 跨层 Python 公开函数签名（严格锁定）

```python
# data_layer.py (Agent A)
def fetch_all(symbols_spec: list[dict], settings: dict, allow_cache: bool = True, include_fx_history: bool = True) -> dict
def fetch_quotes_only(symbols_spec: list[dict], settings: dict, allow_cache: bool = False) -> dict
def fetch_kline_single(symbol: str, settings: dict, years: int = 10, allow_cache: bool = True, anchor_quote: dict | None = None) -> dict
def fetch_fx_history(settings: dict, start_date: str | None = None, end_date: str | None = None, allow_cache: bool = True) -> dict
def resolve_symbol(raw_input: str, settings: dict, allow_network: bool = True) -> dict

# analytics.py (Agent B - 纯函数，零网络、零写盘)
def enrich_full(board: dict, portfolio: dict, alerts: dict, alert_state: dict, settings: dict, compute_profile: str = "phase1_core") -> tuple[dict, dict]
def enrich_quotes_fast(quotes_bundle: dict, prev_board: dict | None, portfolio: dict, alerts: dict, alert_state: dict, settings: dict) -> tuple[dict, dict]
# 返回: (board_out, alert_result)
# alert_result = { "newlyTriggered": [], "activeAlerts": [], "nextAlertState": {}, "needsFullRefresh": bool, "fullRefreshReason": str|None }
```

---

## 5. `AlertRule` 锁定 Schema（B ↔ C 字面对齐）

```json
{
  "id": "alrt_001",
  "enabled": true,
  "symbol": "US:AAPL",
  "category": "price",
  "ruleType": "price_gte",
  "params": { "threshold": 240.0 },
  "triggerMode": "edge",
  "cooldownMinutes": 60,
  "hysteresisPct": 0.2,
  "note": "突破观察位"
}
```
- 通配符 `symbol: "*"` 按全部行展开，状态键强制为 **`f"{ruleId}::{symbol}"`**，防单票锁死全自选；
- RSI 规则统一参数化为 `ruleType: "rsi_gte" | "rsi_lte"` + `params: {"period": 6|12|14|24, "threshold": number}`；
- 5 类 `ruleType` 枚举：
  - `price`: `price_gte`, `price_lte`, `cross_above`, `cross_below`, `break_52w_high`, `break_52w_low`
  - `intraday`: `pct_gte`, `pct_lte`, `amplitude_gte`, `intraday_vol_ratio_gte`, `turnover_gte`
  - `technical`: `macd_golden_cross`, `macd_dead_cross`, `kdj_golden_cross`, `kdj_dead_cross`, `price_cross_ma_up`, `price_cross_ma_down`, `boll_break_up`, `boll_break_low`, `divergence_bull`, `divergence_bear`, `mtf_resonance_change`
  - `extreme`: `rsi_gte`, `rsi_lte`, `kdj_j_gte`, `kdj_j_lte`, `boll_pctb_gte`, `boll_pctb_lte`, `dd_from_52w_lte`, `dca_ma250_bias_lte`
  - `event`: `earnings_within_days`, `new_financial_report`, `announcement_keyword`, `ex_dividend_soon`

---

## 6. 4 份配置文件（`config/`，Owner：C）与文件所有权

- `config/watchlist.json`：`schemaVersion: 2`, `groups`, `benchmarks`（5 大默认）, `items`, `dcaDefaults`
- `config/portfolio.json`（隐私，A 永不读，打包排除）：`schemaVersion: 2`, `baseCurrency: "CNY"`, `cash`, `positions`, `transactions`
- `config/alerts.json`：`schemaVersion: 2`, `globalCooldownMinutes`, `desktopNotify`, `soundAlert`, `rules`
- `config/settings.json`：`schemaVersion: 2`, `data: {secUserAgentEmail, klineYears: 5, dcaKlineYears: 10, timeoutSec: 10, maxWorkers: 6}`, `bollProfile: "population"`, `factorWeights: {value, quality, growth, momentum, lowVol, priceVol}`, `riskThresholds`, `theme`, `colorConvention: "market_adaptive"`, `displayCurrency: "NATIVE"`, `baseCurrency: "CNY"`, `privacyMode: false`, `pollIntervalSec: 30`, `serverPort: 8765`, `autoOpenBrowser: true`

| Owner | 独占文件 / 目录 |
|---|---|
| **Agent A（OLIVA）** | `data_layer.py`, `cache/`, `contracts/data_contract_v2.json` |
| **Agent B（SIMON）** | `analytics.py`, `tests/test_analytics_v2.py`, `tests/fixtures/*.json`, `contracts/indicator_contract_v2.json`, `contracts/factor_contract_v2.json`, `contracts/dca_algorithm_spec.json`, `contracts/alert_rule_spec.json` |
| **Agent C（APPLE）** | `watchboard.py`, `ui/`, `config/`, `state/`, `output/`, `dist/`, `start_server.bat`, `build_snapshot.bat`, `start_watchboard.ps1`, `contracts/ui_config_contract_v2.json`, `README.md` |
| **Agent D（G姐）** | `acceptance_check.py`, `acceptance_report.md`（只读其余全部文件） |
