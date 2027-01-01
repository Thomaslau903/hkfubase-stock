# Agent C · 产品、交互与封装任务卡 v2（Owner：APPLE）

> 必读只读输入：`h:\STOCK AN\contracts\contracts_v2.md`
> 独占文件：`watchboard.py`、`ui/`、`config/`、`state/`、`output/`、`dist/`、`start_server.bat`、`build_snapshot.bat`、`start_watchboard.ps1`、`contracts/ui_config_contract_v2.json`、`README.md`
> 严禁修改其他 Owner 文件；零第三方 Python 依赖、零外部前端 CDN。

## 核心交付要求（Phase 1）
1. 实现 `config/` 4 份默认配置文件及 `*.example.json`（`utf-8-sig` 读、原子写+5 份 `.bak`，支持 v1 单文件自动无损迁移）。
2. 实现 `watchboard.py` 编排入口与双模架构：
   - 脱敏合并 `portfolioOnly` 标的给 A（A 绝不接触持仓数额）；调用 `fetch_all/fetch_quotes_only` → `enrich_full/enrich_quotes_fast` → 原子写 `state/alert_state.json`；
   - 静态快照模式：零依赖内联 `ui/` 产出 `<2MB` 单文件 `output/watchboard.html`；`--redact-portfolio` 连根剔除 `portfolio` 及 6 处 `portfolioOnly` 载荷；
   - `--serve` 本地服务：`ThreadingHTTPServer` 仅绑 `127.0.0.1` + 随机 `X-WB-Token` 防护（无 Token 写接口返 403）+ 盘中自适应轮询 + `needsFullRefresh` 每日 1 次/5 分钟冷却锁；
   - `--package` 输出干净 `dist/stock_watchboard_v2_win.zip`（黑名单排除隐私持仓、缓存、状态、输出）。
3. 实现模块化 `ui/`（`window.WB` IIFE 零 ES Module，安全 `<script id="wb-bootstrap-data" type="application/json">` Unicode 转义 + CSP）：
   - 双层吸顶顶栏（三市场自动夏令时钟、5 大基准、汇率、3 态红绿、4 态币种、隐私遮罩、暗黑/浅色）；
   - 8+1 工作台（自选总览+全景抽屉、跨币种持倉、26 指标+双层 Canvas 日K、三市场基本面+错配徽章、6 因子评分榜+雷达+滑杆、多市场三策略定投、三市场公告+中文摘要、5 类预警中心+桌面通知）；
   - `05_indicators_lite.js` 严格实现 6 绘图指标并接入 `chartSeedState`；`07_dca.js` 与 B 黄金向量误差 `<=0.01`。
4. 编写纯 ASCII Windows 脚本 `start_server.bat`、`build_snapshot.bat`（含 `cd /d "%~dp0"`、`chcp 65001 >nul`、`PYTHONUTF8=1`）与 `start_watchboard.ps1`。
