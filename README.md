# HKFUBASE · A / 港 / 美三市场免费投研盯盘工作台 v2.1（浅色 LuCI 版）

> **零第三方 Python 依赖 · 零付费 API Key · 零外部前端 CDN · 浅色 OpenWrt/iStoreOS LuCI 工作台美学 · 支持本地双模 & `stock.hkfubase.com` 公网部署**

本系统面向个人跨市场投资者与投研人员，覆盖 **A股（CN）**、**港股（HK）** 与 **美股（US）** 股票、ETF 及 ADR，基于 Python 3.11+ 纯标准库与原生 HTML/CSS/Canvas 构建，支持「**离线静态快照**」、「**静态脱敏网站 (`--build-site`)**」与「**在线交互服务 (`--serve` + 可选密码认证)**」三种模式。

---

## 一、快速上手（Windows / Linux / macOS）

### 1. 启动本地交互工作台（推荐，支持盘中自动轮询与界面编辑配置）
Windows 双击 `start_server.bat`，或命令行运行：
```powershell
python watchboard.py --serve
```
默认仅监听本机回环 `http://127.0.0.1:8765/`，免登录直开并受随机 `X-WB-Token` 防护。

### 2. 公网 / Docker 交互服务模式（带浅色 LuCI 密码登录页）
```bash
WB_ACCESS_PASSWORD="YourStrongPassword" python watchboard.py --serve --host 0.0.0.0 --port 8765 --no-browser
```
未登录访客自动展示浅色 LuCI 认证页，验证通过后签发 **HMAC-SHA256 `HttpOnly` Cookie**，写操作继续受 `X-WB-Token` 与同源 `Origin` 双重防护。

### 3. 生成单文件离线静态快照（`< 2MB`，可离线双击打开）
Windows 双击 `build_snapshot.bat`，或运行：
```powershell
python watchboard.py --no-cache
# 输出：output/watchboard.html
```

### 4. 一键构建公网脱敏静态网站目录（`site/`，面向 `stock.hkfubase.com`）
```powershell
python watchboard.py --build-site --no-cache
# 默认自动脱敏 (--redact-portfolio)，输出：
#   site/index.html, site/CNAME, site/robots.txt, site/_headers, site/.nojekyll
```
完整阿里云 `hkfubase.com` 上线指南（ESA Pages / GitHub Pages Actions / 阿里云 ECS Docker 3 条路径）请见：[deploy/README_DEPLOY_HKFUBASE.md](deploy/README_DEPLOY_HKFUBASE.md)。

### 5. 打包纯净分发压缩包（自动排除隐私持仓、缓存、状态、输出与站点产物）
```powershell
python watchboard.py --package
# 输出：dist/stock_watchboard_v2_win.zip
```

---

## 二、4 份配置文件说明（`config/`）

所有配置文件支持 **UTF-8 / Windows 记事本 UTF-8 BOM (`utf-8-sig`)** 自动兼容，通过界面修改配置时采用 **原子写盘 + 自动保留最近 5 份 `.bak1~.bak5` 备份**，且支持 **v1 旧版单文件配置自动无损迁移**。

| 文件 | 用途 | 隐私与打包策略 |
|---|---|---|
| `config/watchlist.json` | 自选标的（Canonical `{EXCHANGE}:{CODE}`）、分组、5 大默认基准指数、定投默认参数 | 随示例模板提供 |
| `config/portfolio.json` | 跨三市场多币种现金、持仓数量与成本 | **严格隐私**：数据层永不读取、`--package` 自动排除、`--redact-portfolio` / `--build-site` 零残留剔除 |
| `config/alerts.json` | 5 大类预警规则（价格 / 盘中 / 技术 / 极值 / 事件），支持 `*` 通配符与参数化 `rsi_lte` | 规则状态落盘 `state/alert_state.json` |
| `config/settings.json` | 默认 `"theme": "light"`（浅色 LuCI）、`bollProfile`、6 维因子权重、红绿与币种口径、可选 `webAuthPassword` | 支持界面一键切换并记忆 |

---

## 三、核心投研功能（LuCI 左侧分栏 8+1 工作台）

- **浅色 LuCI 工作台布局**：`#f2f5f9` 浅灰微蓝画布 + `#ffffff` 锐利卡片 + 经典 `228px` 左侧固定导航栏（**状态监控 / 量化投研 / 工具与披露** 3 组菜单，激活左竖蓝条 `#0069d6`，窄屏自动收折抽屉）+ 顶栏三市场自动夏令实时时钟、5 大基准指数与三市场参考汇率，保留浅/深双主题动态配色切换。
- **v2.1 投研增强展示**：
  1. **自选总览 + 全景抽屉**：支持 ETF `IOPV`、场内折溢价（正溢价橙红高亮提醒避险）与 `navStatus` 标签（实时估算 / T-1净值）、港股 1 手入场金额、美股盘前/盘后独立副标签与 3 大降级警示条。
  2. **跨币种持仓诊断**：正盘统一基准币种净值核算、当日股价/汇兑/交叉零残差拆解、美股盘前盘后独立叠加层、敞口分布与 HHI 集中度风险监控。
  3. **技术面与双层 Canvas 日K线**：支持滚轮缩放、拖拽平移、十字准星与 `chartSeedState` 零误差递推；当 `isChoppy === true` 时醒目展示 **`[震荡市 CHOPPY · 信号折半]`** 与趋势拟合 `R²`。
  4. **跨市场基本面**：标注最新 `periodType`（`Q3` / `H1` / `FY` 等）防异构报告期误比，支持财报币种错配提示、ETF 折溢价卡片与多期盈利趋势图。
  5. **因子与相关性实验室**：6 维权重动态滑杆 + 雷达图 + 小样本 `<15` 门禁；下方内置 **跨市场相关性热力图（`weekly26` 周频主 / `daily60` 日频辅 + 高相关伪分散警示）** 与 **纯量价因子无重叠 Spearman RankIC / ICIR 有效性检验卡**。
  6. **智能 ETF 定投、三市场官方公告 & 5 类预警中心**：UTC 整数天四策略同台回测（XIRR / TWRR / 双口径最大回撤）、巨潮/披露易/SEC 官方公告 4 分类、以及 `ruleId::symbol` 防抖预警与桌面通知。
