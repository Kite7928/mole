# 启星（Qixing）

面向单管理员的微信公众号内容生产工作台。保留手工主题/正文/链接、RSS/RSSHub 订阅和可信来源白名单；自动化仅可创建**微信公众号草稿**，不会自动正式发布。

**品牌标语**：从热点到草稿，一颗星的距离。

## 5 分钟启动

默认形态是纯本地单进程：SQLite + 进程内定时抓取，**不需要 Docker、Redis 或 ARQ Worker**。

1. 复制环境变量：`.env.example` → `.env`（示例默认 `DEBUG=true` 供本地使用；生产必须改为 `DEBUG=false`、`ADMIN_SESSION_SECURE=true`，并设置管理员密码与 session 密钥）。
2. 安装依赖：

```powershell
Set-Location backend
python -m pip install -r requirements.txt

Set-Location ..\frontend
npm install
```

3. 迁移并启动后端 + 前端：

```powershell
Set-Location backend
python -m alembic -c alembic.ini upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 另开终端
Set-Location frontend
npm run dev
```

4. Windows 可直接双击根目录 `start-simple.bat`，脚本会完成迁移并启动前后端。
5. 打开 `http://127.0.0.1:3000/login`（若开了系统代理，优先用 127.0.0.1 而不是 localhost），使用管理员账号登录。

可选：需要 Redis 队列或多人部署时，再启动 `docker compose up -d redis` 与 `python -m arq app.worker.WorkerSettings`。Redis 不可用时后端会自动降级为进程内定时抓取，不影响页面使用。

浏览器通过同源 `/backend-api/` 调用后端；会话 Cookie 为 `HttpOnly`，生产必须 `Secure; SameSite=Lax`。

## 主用户旅程（产品路径）

1. **热点发现**：RSS / RSSHub / 可信来源汇聚热点。
2. **选题与工作台**：筛选、沉淀选题，进入写作工作台。
3. **成稿与增强**：AI 辅助起草/润色，控制敏感与结构。
4. **主题与配图**：应用 GZH 主题规范，生成配图/预览。
5. **草稿同步**：仅创建微信公众号**草稿**，不自动正式群发。

相关规格：

- [热点 80/20 体验设计](docs/superpowers/specs/2026-07-20-hotspots-80-20-experience-design.md)
- [经典筛选与日常工作台](docs/superpowers/specs/2026-07-23-classic-filter-daily-workbench.md)
- [文档索引](docs/README.md)

## 目录地图

| 路径 | 作用 |
|---|---|
| `backend/` | FastAPI 服务、模型、迁移、测试 |
| `frontend/` | Next.js 工作台 UI |
| `docs/` | 产品规格、架构说明、归档计划 |
| `docs/archive/plans/` | 历史实施计划归档（单一事实源） |
| `ops/` | Nginx / 日志栈等运维配方 |
| `plans/` | 仅保留入口说明，正文见 archive |
| `temp/` | 本地临时脚本（应被 gitignore，勿提交） |
| `logs/` / `uploads/` | 运行时产物（应被忽略） |
| `.workflow/` | Maestro session / specs / knowhow |
| `.trellis/` | Trellis 工作流资产 |
| `docker-compose.yml` | 可选依赖编排（Redis / Postgres / RSSHub） |
| `start-simple.bat` | Windows 本地一键启动（无需 Docker） |

## 生产部署

- 前端对外暴露 HTTPS 443；后端只监听 loopback 或私有网络，不直接对公网暴露 8000。
- 使用 [Nginx 示例](ops/nginx/gzh.conf.example) 将 `/backend-api/` 反代到后端，并传递 `Host`、`X-Forwarded-For`、`X-Forwarded-Proto`。
- 不要用 Nginx Basic Auth 替代应用管理员登录。
- 微信 / AI / 图片密钥只放部署环境变量；设置页只展示状态，不回显密钥。

## 验证命令

```powershell
Set-Location backend
python -m pytest tests/test_application_bootstrap.py tests/test_auth_api.py tests/test_secret_boundaries.py -q
python -m alembic -c alembic.ini current

Set-Location ..\frontend
npm run type-check
npm run build
```

## 仓库卫生（产品约束）

- 不要提交 `*.log`、`*.bak`、`*.db`、`temp/`、`tsbuildinfo`、本地验证 stdout/stderr。
- 历史计划写入 `docs/archive/plans/`，并更新 [docs/README.md](docs/README.md)。
- 根目录无 Node 工作区时，不要保留无意义的根 `package-lock.json`。

## 文档

- [文档索引](docs/README.md)
- [历史计划归档](docs/archive/plans/INDEX.md)
- [GZH 主题包](docs/architecture/gzh-theme-pack.md)
