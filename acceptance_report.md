# 04 QA Gate 独立验收报告（v2.1 · Light LuCI 网站版）

> **验收负责人**：G姐（Agent D · 独立验收门禁）  
> **验收时间**：2027-01-01（UTC+8）  
> **运行环境**：Windows · `h:\STOCK AN` · Python `3.13.16` · Node `v24.17.0`  
> **最终门禁结论**：**`PASS`（P0 = 0 · P1 = 0 · P2 = 0 · 42/42 全绿通过）**

---

## 一、v2.1 + 浅色 LuCI 网站升级验证总览

- **执行命令**：`python "h:\STOCK AN\acceptance_check.py"`（耗时 `17s`，退出码 `0`）
- **新增 v2.1 全部 6 项专项门禁（6/6 PASS）**：
  1. `L1-NOFUNDGZ-A/B/C`：三模块 AST 全扫描禁用已下线 `fundgz.1234567.com.cn`（改接天天基金 `FundMNFInfo` 补齐 CN ETF/QDII `iopv` & `premiumDiscountPct`，实测抓出 `SH:513100` +18.67% 溢价、`SH:510300` +0.06% 溢价）。
  2. `L1-V21-CORR`：双轨相关性矩阵 `corrMatrix.weekly26`（ISO 周对齐消时区差）+ `daily60` 非空，识别 `12` 标的、`9` 组高相关对。
  3. `L1-V21-RANKIC`：纯量价因子无重叠 Spearman RankIC / ICIR 非空（`24` 期，诚实排除 `['value', 'quality', 'growth']`）。
  4. `L1-V21-CHOPPY`：震荡市滤网（`ADX<20 & R²<0.30`）覆盖 `12/12` 标的。
  5. **持久化熔断 + 港股全量表**：`cache/circuit_state.json` 跨次生效；`cache/hkex_activestock.json`（16,854 条）零 `prefix.do` 命中港交所公告。
  6. **静态网站发布目录 `site/`**：`python watchboard.py --build-site` 产出 `site/index.html`（`1,403,094 bytes ≈ 1.34 MB`、`redacted=True`、`portfolio=None`、`CNAME=stock.hkfubase.com`、`robots.txt`、`_headers`、`.nojekyll`）。

---

## 二、42 项双层门禁量化实测结果

- **Layer 1（纯 Python · 38/38 PASS）**：
  - 7 份冻结契约合法；三模块 `py_compile` + 纯标准库 AST + 零 `fundgz` + 隐私/纯函数红线全绿；
  - Agent B 单元测试 **`25/25 PASS`（`990ms`）**；50 标的 `enrich_quotes_fast` 平均 **`1.54ms`**（`<30ms` 红线）；
  - 全量 `--no-cache` 实盘 **`7.50s`**；`output/watchboard.html` **`1379.1 KB`**（`<2MB`，数据岛安全转义 + CSP + 零 CDN + 20 模块内联）；
  - 三市场 `12/12` 报价 + `5/5` 基准 + `fxRates`/`prevMatrix` + `12/12` 指标与 `chartSeedState` + 三市场多期财报/官方公告全命中；
  - 源站直连核价：`SH:600519` (`0.00%`)、`HK:00700` (`0.00%`)、`US:AAPL` (`0.00%`)；
  - `--serve` 127.0.0.1 启动 `200 OK`、无 `X-WB-Token` 的 `PUT` 返 **`403`**、`/api/board?scope=quotes` `200 OK`（`290ms`）；
  - `--redact-portfolio` 隐私金丝雀 `US:CNRY99` 残留 **`0`**；纯 ASCII `.bat` & `dist/stock_watchboard_v2_win.zip`（58 文件，`524.3KB`，零隐私/零缓存）全绿。
- **Layer 2（Node.js v24 · 4/4 PASS）**：
  - 拼装 JS `node --check` 100% 通过；
  - 绘图 6 指标（含 `chartSeedState`）`maxDiff = 2.84e-14`（`<1e-6`）；
  - 智能定投 7 组用例 `maxDiff = 4.89e-05`（`<=0.01`）；
  - 6 因子滑杆 4 组预设 `maxDiff = 1.42e-14`（`<1e-6`）。
