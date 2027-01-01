# Agent A · 数据层任务卡 v2（Owner：OLIVA）

> 必读只读输入：`h:\STOCK AN\contracts\contracts_v2.md`
> 独占文件：`data_layer.py`、`cache/`、`contracts/data_contract_v2.json`
> 严禁修改其他 Owner 文件，严禁读取 `config/portfolio.json`，仅使用 Python 3.11+ 标准库。

## 核心交付要求（Phase 1）
1. 实现 `contracts/data_contract_v2.json` 机器可读 Schema。
2. 实现 `data_layer.py` 5 个公开函数：`fetch_all`、`fetch_quotes_only`、`fetch_kline_single`、`fetch_fx_history`、`resolve_symbol`。
3. 覆盖 A股(CN) / 港股(HK) / 美股(US) + 5 大基准指数（`IDX:SH000300`, `IDX:HKHSI`, `IDX:HKHSTECH`, `IDX:USSPX`, `IDX:USNDX`）：
   - Canonical Symbol `{EXCHANGE}:{CODE}` 与 v1 别名兼容；美股 105/106/107 零 Token 自动探测；港股 `boardLot`；CN `f100` 与 US SEC `sic` 零额外请求行业/金融豁免映射；
   - 批量行情主源（东财 `ulist.np/get` <=30/批 + 腾讯 `qt.gtimg.cn` <=40/批），`fetch_quotes_only` 50 股 <1.5~2s；
   - 长历史日K拉东财 `fqt=2` 存盘（分片 `cache/klines/{safe_symbol}.json` 免疫 Windows 保留字），内存 4 级安全锚点缩放为 `qfq_geometric`（永不负价，停牌/次新安全）；
   - 三市场多期财报（12~20期，带 `noticeDate`/`reportCurrency`/`currencyMismatchWithQuote`/`periodType`/`isCumulative`/`accountingStandard`）+ 美股金融股自动切 SEC XBRL 裁剪（<50KB 落盘，<=5 req/s，合规 User-Agent）；
   - 三市场官方公告（CN 巨潮、HK 披露易两步接口、US SEC Submissions）+ 零 LLM 4 分类 `category` + 美股 `titleZh`；
   - Frankfurter 历史汇率 `fxHistory` + 零请求派生 `fxRates.prevMatrix`；Windows 零依赖 DST Session 引擎（含 `elapsedMinutes` & `lastBarComplete`）。
4. 全部自检在 Windows `h:\STOCK AN` 下实盘跑通，空值严格 `null`，单位统一原币元与股。
