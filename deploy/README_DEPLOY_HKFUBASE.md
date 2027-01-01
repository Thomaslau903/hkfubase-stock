# `stock.hkfubase.com` 三市场投研工作台 · 上线部署实战指南

> 面向已拥有阿里云域名 **`hkfubase.com`** 的个人投资者，提供 **3 条按需可选的上线路线**（从 0 服务器费用到全功能在线交互带密码保护），全部适配全新 **浅色 LuCI 工作台 UI**。

---

## 路线速览对比

| 路线 | 费用 | 交互能力 | 持仓隐私安全 | 适用人群 |
|---|---|---|---|---|
| **路径 A：阿里云免费 ESA Pages** | **¥0**（免费版） | 只读看盘 + K线缩放 + 定投回测 + 因子滑杆 + 相关性热力图 | 默认 `--build-site` 自动彻底脱敏 | 已有阿里云 `hkfubase.com`，希望国内访问飞快、最快 5 分钟上线 |
| **路径 B：GitHub Pages + Actions** | **¥0** | 只读看盘 + 全交互图表，**A/港/美交易时段全自动定时刷新** | 自动脱敏、仓库永不存 `portfolio.json` | 零维护、全自动定时更新实盘快照 |
| **路径 C：阿里云轻量 / ECS + Docker** | 服务器年费 | **全功能**：在线增删自选、编辑持仓、管理预警、盘中自动轮询 | **浅色 LuCI 登录页 + `WB_ACCESS_PASSWORD` + HMAC HttpOnly Cookie + HTTPS** | 需要手机/电脑随时随地管理私人持仓与预警 |

---

## 路径 A：阿里云免费 ESA Pages 直接领用绑定（5 分钟极速上线 · ¥0）

阿里云边缘安全加速 **ESA Pages** 可直接托管静态站点并无缝对接您同账号下的 `hkfubase.com` 域名，自带国内/全球边缘 CDN 与免费 HTTPS 证书。

### 第 1 步：本地生成脱敏静态网站目录 `site/`
在项目根目录 `h:\STOCK AN` 运行：
```powershell
python watchboard.py --build-site --no-cache
```
命令会自动生成 `site/` 目录（**默认强制开启 `--redact-portfolio`，零持仓隐私泄露**）：
- `site/index.html`（完整浅色 LuCI 单文件网站，`< 2MB`，零外部 CDN）
- `site/CNAME`（内容 `stock.hkfubase.com`）
- `site/robots.txt`（禁止搜索引擎收录）
- `site/_headers`（安全响应头 + 缓存控制）

### 第 2 步：在阿里云控制台领用 ESA Pages 并部署
1. 登录阿里云控制台，搜索并进入 **边缘安全加速 ESA** → 领用 **免费版套餐**（若尚未开通）→ 将 `hkfubase.com` 接入站点（按提示切换 NS 或 CNAME 接入）。
2. 进入左侧菜单 **边缘计算 → Pages（边缘函数与 Pages）** → 点击 **创建项目**：
   - **方式 A1（直接上传）**：选择 **直接上传**，将本地生成的 `site/` 文件夹拖入上传并点击部署。
   - **方式 A2（关联 GitHub 自动更新，推荐）**：将本仓库推送至您的 GitHub 私有/公开仓库（确认 `.gitignore` 已排除 `config/portfolio.json`），在 ESA Pages 中选择关联该仓库：
     - 构建命令：`python3 watchboard.py --build-site --no-cache`
     - 输出目录：`site`
3. 在项目 **自定义域名** 中添加 `stock.hkfubase.com`，阿里云会自动配置边缘路由与免费 SSL/TLS 证书。

---

## 路径 B：GitHub Pages + GitHub Actions 免费全自动刷新（零服务器费 · ¥0）

项目已内置即用工作流 [`.github/workflows/update_site.yml`](../.github/workflows/update_site.yml)，会在 **A股 / 港股 / 美股交易时段自动拉取三市场实盘数据** 并重新发布到 `https://stock.hkfubase.com`。

### 第 1 步：推送代码到 GitHub
> ⚠️ **隐私红线**：推送前请务必确认 **`config/portfolio.json` 没有被 `git add`**（切勿将私人持仓推送到公共仓库！）。

```powershell
git init
git add watchboard.py data_layer.py analytics.py ui/ config/watchlist.json config/settings.json config/alerts.json config/*.example.json deploy/ scripts/ .github/ README.md
git commit -m "Deploy HKFUBASE LuCI Watchboard"
git branch -M main
git remote add origin https://github.com/<你的GitHub用户名>/<仓库名>.git
git push -u origin main
```

### 第 2 步：开启 GitHub Pages 与 Actions
1. 打开 GitHub 仓库 → **Settings → Pages**：
   - **Build and deployment → Source** 选择 **`GitHub Actions`**。
2. （可选）在 **Settings → Secrets and variables → Actions** 中新增 Repository Secret：
   - Name: `SEC_USER_AGENT`
   - Value: `HKFuBaseWatchboard/2.1 (你的真实邮箱@hkfubase.com)`（让美股 SEC EDGAR 财报与公告接口长期稳定）。
3. 进入仓库 **Actions** 页面 → 选中 **`Update & Deploy HKFUBASE Watchboard (GitHub Pages)`** → 点击 **Run workflow** 立即触发首次构建。

### 第 3 步：在阿里云云解析 DNS 绑定 `stock.hkfubase.com`
登录阿里云控制台 → **云解析 DNS** → 点击 `hkfubase.com` → **添加记录**：

| 记录类型 | 主机记录 | 解析线路 | 记录值 | TTL |
|---|---|---|---|---|
| **CNAME** | `stock` | 默认 | `<你的GitHub用户名>.github.io` | 10 分钟 |

等待 DNS 生效（通常 1~5 分钟）后，回到 GitHub **Settings → Pages**：
- Custom domain 会自动识别 `site/CNAME` 中的 `stock.hkfubase.com`；
- 勾选 **Enforce HTTPS**，即可通过 **`https://stock.hkfubase.com`** 访问全自动刷新的三市场盯盘工作台！

---

## 路径 C：阿里云轻量应用服务器 / ECS + Docker 全功能带密码上线

如果您需要在手机/办公室电脑上 **随时在线增删自选、实时编辑私人持仓与预警规则**，推荐在阿里云轻量服务器/ECS（哪怕 2C2G 最低配也绰绰有余，纯 Python 标准库内存占用 `< 120MB`）用 Docker 一键部署。

### 第 1 步：在阿里云 DNS 添加 A 记录
登录阿里云 **云解析 DNS** → `hkfubase.com` → 添加记录：

| 记录类型 | 主机记录 | 记录值 | TTL |
|---|---|---|---|
| **A** | `stock` | `<你的阿里云服务器公网 IP>` | 10 分钟 |

同时确保服务器安全组/防火墙放行 **`80`（HTTP）** 与 **`443`（HTTPS）** 端口（**无需放行 8765 端口**，由本机 Nginx 反向代理保护）。

### 第 2 步：在服务器上传代码并启动 Docker 服务
```bash
# 1. 登录服务器后进入项目目录（例如 /opt/stock-watchboard）
cd /opt/stock-watchboard/deploy

# 2. 设置强访问密码与 SEC User-Agent（强烈建议写入 .env 文件，权限 chmod 600 .env）
cat > .env << 'EOF'
WB_ACCESS_PASSWORD=请替换为至少16位强密码_例如HkFu#2027!9xQ
SEC_USER_AGENT=HKFuBaseWatchboard/2.1 (admin@hkfubase.com)
EOF
chmod 600 .env

# 3. 一键构建并后台启动（零 pip 依赖，镜像构建约 5 秒）
docker compose up -d --build

# 4. 验证容器健康状态
docker compose ps
curl -s http://127.0.0.1:8765/api/health
```
- 启用 `WB_ACCESS_PASSWORD` 后：
  - 未登录访客访问主页会看到 **浅色 LuCI 登录认证页**；
  - 所有未认证 `/api/*` 请求直接返回 `401`；
  - 登录校验通过后签发 **HMAC-SHA256 `HttpOnly; SameSite=Lax; Secure` Cookie**，写接口继续叠加每会话随机 `X-WB-Token` 双重防护，并内置防爆破限速（5 分钟内最多 10 次失败）。

### 第 3 步：配置 Nginx 反向代理 + 免费 HTTPS 证书
```bash
# 1. 复制内置 Nginx 配置模板
sudo cp /opt/stock-watchboard/deploy/nginx_stock_hkfubase.conf /etc/nginx/conf.d/stock.hkfubase.com.conf

# 2. 申请 Let's Encrypt 免费证书（或直接从阿里云 SSL 证书控制台下载免费 DV 证书放入 /etc/nginx/ssl/）
sudo mkdir -p /var/www/certbot
sudo certbot certonly --webroot -w /var/www/certbot -d stock.hkfubase.com

# 3. 校验并重载 Nginx
sudo nginx -t && sudo systemctl reload nginx
```
打开浏览器访问 **`https://stock.hkfubase.com`**，输入密码即可进入完整的个人在线投研工作台！

### 第 4 步（可选）：纯静态 Cron 定时刷新脚本（不跑常驻服务也可用）
如果您只想用服务器上的 Nginx 托管纯静态脱敏站点，可直接用内置脚本 [`scripts/refresh.sh`](../scripts/refresh.sh) 配置 Crontab：
```bash
chmod +x /opt/stock-watchboard/scripts/refresh.sh
crontab -e
```
添加交易时段自动刷新任务（东八区）：
```cron
# A股/港股交易日 09:45, 11:35, 15:10, 16:15 刷新
45 9,11 * * 1-5 /opt/stock-watchboard/scripts/refresh.sh --site --no-cache --site-dir /var/www/stock.hkfubase.com >> /var/log/wb_refresh.log 2>&1
10 15 * * 1-5 /opt/stock-watchboard/scripts/refresh.sh --site --no-cache --site-dir /var/www/stock.hkfubase.com >> /var/log/wb_refresh.log 2>&1
15 16 * * 1-5 /opt/stock-watchboard/scripts/refresh.sh --site --no-cache --site-dir /var/www/stock.hkfubase.com >> /var/log/wb_refresh.log 2>&1
# 美股夜盘 22:00, 次日 05:10 刷新
0 22 * * 1-5 /opt/stock-watchboard/scripts/refresh.sh --site --no-cache --site-dir /var/www/stock.hkfubase.com >> /var/log/wb_refresh.log 2>&1
10 5 * * 2-6 /opt/stock-watchboard/scripts/refresh.sh --site --no-cache --site-dir /var/www/stock.hkfubase.com >> /var/log/wb_refresh.log 2>&1
```

---

## 安全检查清单（上线前必核对）
1. **私密持仓防泄露**：公开部署路径 A / B 严禁提交 `config/portfolio.json`，且 `--build-site` 默认已强制脱敏。
2. **公网服务必设密码**：路径 C 使用 `--host 0.0.0.0` 时务必通过 `WB_ACCESS_PASSWORD` 设置高强度密码，并始终通过 Nginx HTTPS 暴露，不要裸奔 HTTP。
3. **防搜索引擎收录**：静态站点已内置 `robots.txt` 与 `X-Robots-Tag: noindex, nofollow`，Nginx 模板同样内置禁止收录头。
4. **合规 SEC 请求头**：长期运行建议在环境变量中配置真实联系邮箱 `SEC_USER_AGENT`，避免美股财报/公告被 SEC 限流。
