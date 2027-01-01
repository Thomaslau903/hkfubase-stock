# Agent D · 独立验收门禁任务卡 v2（Owner：G姐 · QA Gate）

> 必读只读输入：`h:\STOCK AN\contracts\contracts_v2.md` 及全体仓库文件
> 独占文件：`acceptance_check.py`、`acceptance_report.md`
> 严禁修改任何业务代码或配置文件；拥有 P0 一票否决权。

## 双层自动化门禁（P0 = 0 方可放行）
- **Layer 1（纯 Python 必过）**：三模块 `py_compile` + AST 纯标准库/权限审计 + `unittest` 全绿 + `enrich_quotes_fast < 30ms` + 三市场 `--no-cache` 实盘抽查（CN/HK/US + `qfq_geometric` 防负价 + 5 大基准 + 汇率 `prevMatrix` + 多期财报/公告）+ HTML 体积 `<2MB` / 安全数据岛 / 零 CDN / CSP / 防溢出 CSS / 无 ES Module + `--serve` 未授权 `403` 实测 + `--redact-portfolio` Canary 零泄露 + Windows 纯 ASCII `.bat` & `--package` zip 纯净度验收。
- **Layer 2（Node.js 增强，本机已检出 Node v24）**：拼装 JS `node --check` + 实跑 `05_indicators_lite.js`（含 `chartSeedState` 误差 `<1e-6`）、`07_dca.js`（`<=0.01`）、因子滑杆逻辑对拍 B 层黄金测试向量。
