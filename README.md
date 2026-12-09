# 启星（Qixing）

面向单管理员的微信公众号内容生产工作台。热点发现 → 选题 → AI 成稿 → GZH 主题排版 → 微信公众号草稿，全流程在本地浏览器完成。

自动化只创建**微信公众号草稿**，不会自动正式发布。

**品牌标语**：从热点到草稿，一颗星的距离。

## 技术栈

- 后端：FastAPI + SQLAlchemy 2（异步）+ Alembic，默认 SQLite，可选 PostgreSQL
- 前端：Next.js 14（App Router）+ TypeScript + Tailwind CSS
- 队列：ARQ + Redis（可选）；Redis 不可用时自动降级为进程内定时抓取
- AI：OpenAI 兼容协议 / DeepSeek / Claude / Gemini / 智谱 / 通义等

## 环境要求

- Python 3.10+
- Node.js 20+
- 无需 Docker、Redis 或 PostgreSQL 即可运行本地单进程形态

## 管理员秘密

`ADMIN_INITIAL_PASSWORD` 与 `ADMIN_SESSION_SECRET` 不写入 `.env`、仓库文件或命令行参数。直接运行 `start-simple.bat` 时：

- 未设置 `ADMIN_USERNAME` 时默认使用 `admin`。
- 未设置 `ADMIN_INITIAL_PASSWORD` 时，脚本在同一控制台用 PowerShell 隐藏输入提示，密码只注入本次启动进程及其子进程，不落盘。
- 未设置 `ADMIN_SESSION_SECRET` 时自动生成随机值，只存在于本次进程环境。

也可以预先在启动终端设置环境变量，脚本会直接使用：

```powershell
$env:ADMIN_USERNAME = "admin"
$secure = Read-Host -AsSecureString "管理员初始密码"
$env:ADMIN_INITIAL_PASSWORD = [Net.NetworkCredential]::new('', $secure).Password
$env:ADMIN_SESSION_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
```

需要长期免提示时，可用 Windows Credential Manager（pwsh 7 + `TUN.CredentialManager` 3.0.2）保存密码，并在启动前读入 `ADMIN_INITIAL_PASSWORD` 进程环境变量；也可使用用户级环境变量。AI、微信、图片密钥同样只放进程环境变量或应用内的运行时加密配置，不写入仓库文件。

## 快速启动

### Windows 一键启动

双击 `start-simple.bat`，或在 PowerShell / cmd 中执行：

```powershell
.\start-simple.bat
```

未预先设置管理员环境变量时，启动脚本会先提示输入管理员初始密码；后续运行未预设时也会提示，请输入同一密码。会话密钥缺少时自动生成。当前不是交互式控制台（stdin 被重定向或无输入）且缺少密码时，脚本会明确报错并以非零退出码结束，不会挂起或猜测密码。

首次运行会依次完成：

1. 如缺少管理员环境变量，隐藏输入管理员密码并自动生成会话密钥。
2. 从 `.env.example` 生成仅含非秘密配置的 `.env`（已存在则保留）。
3. 创建应用专用 `.venv`，并用其中的解释器安装 `backend/requirements.txt`。
4. 前端缺少依赖时执行 `npm ci`，随后构建生产包（`next build`，通常 30-60 秒）。
5. 数据库结构与代码不一致时，用 `.venv` 的解释器执行 Alembic 迁移。
6. 启动后端与前端；两个服务窗口会保持打开（运行输出写入 `logs/launcher/`），关闭窗口即停止对应服务。启动器以 100 毫秒间隔轮询 `/api/health/` 与 `/login` 确认就绪。

后续运行的复用策略：

- `.venv\.requirements.sha256` 保存 `backend/requirements.txt` 内容与 Python 主次版本的指纹。指纹一致时跳过 pip 并打印「后端依赖未变化，跳过安装」；首次运行、`.venv` 缺失或 `requirements.txt` 变化时自动重新安装，安装成功后才更新指纹。
- 数据库版本已是 Alembic head 时跳过迁移。
- 前端依赖存在且 `.next` 构建产物不早于源码与配置时，用 `next start` 直接提供已构建页面（约 1 秒内就绪）；源码有更新或构建失败时回退到 `next dev`，首次编译页面通常 20-60 秒。
- 依赖与构建产物均有效时，本机实测三次预热启动为 5.9-7.1 秒。

任一步失败都会打印原因并以非零退出码结束；8000 或 3000 端口被占用时会明确报错退出，不会结束其他进程。

> 管理员密码只在本次进程环境中使用，不写入脚本、`.env` 或日志。

### 手动启动

```powershell
# 1. 非秘密配置（已存在则保留）
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 2. 管理员秘密只放在当前进程环境（手动启动不会提示，需先设置，见上方“管理员秘密”）

# 3. 应用专用 venv
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 4. 迁移并启动后端
Set-Location backend
..\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 5. 前端（另开终端）
Set-Location frontend
npm ci
npm run dev
```

打开 `http://127.0.0.1:3000/login`，使用管理员账号与刚才输入的密码登录。若系统开了代理，优先使用 `127.0.0.1` 而不是 `localhost`。

后端接口文档：`http://127.0.0.1:8000/docs`；健康检查：`GET /api/health/`。

## 配置

非秘密配置通过 `.env` 或环境变量注入，示例见 `.env.example`。

- `DATABASE_URL`：默认 `sqlite+aiosqlite:///./backend/app.db`，相对路径按仓库根目录解析；生产可切换 PostgreSQL。
- `ADMIN_USERNAME`：管理员账号名，未设置时启动脚本默认 `admin`，也可放 `.env`；密码与会话密钥只存在进程环境变量。
- `DEBUG` / `ADMIN_SESSION_SECURE`：本地默认 `true` / `false`；生产必须 `false` / `true`。
- `REDIS_URL`：可选，仅用于 ARQ 任务队列；连接失败不会阻断启动。
- `OPENAI_*` / `DEEPSEEK_*` / `CLAUDE_*` / `GEMINI_*` 等：AI 提供商密钥，只放进程环境变量或设置页的运行时加密配置。
- `WECHAT_APP_ID` / `WECHAT_APP_SECRET`：仅用于创建微信公众号草稿。
- `HOTSPOT_EXTERNAL_PROXY`：仅 Reddit / Bluesky / X 等外网源使用，国内源直连；支持 `http://`、`https://`、`socks5://` 与 `socks5h://`（socks5h 自动规范化为 socks5），代理未启动只影响外网抓取，不阻断本地启动。

不要提交 `.env`；`.env`、`.venv`、`logs/`、`uploads/` 均已被 `.gitignore` 排除。

## 数据库迁移

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic -c alembic.ini upgrade head   # 新库建表 / 升级到最新
..\.venv\Scripts\python.exe -m alembic -c alembic.ini current
```

迁移脚本位于 `backend/alembic/versions/`，共 12 个版本，覆盖旧库基线、管理员认证、可信来源流水线、运行时凭据、GZH 主题、敏感词词库等结构。

## 测试与构建

```powershell
# 后端全量回归
Set-Location backend
..\.venv\Scripts\python.exe -m pytest tests -q

# 前端类型检查、单测、生产构建
Set-Location ..\frontend
npm ci
npm run type-check
npm test          # 单测为 .mts，依赖 Node 内置 TypeScript 执行，需要 Node 24
npm run build
```

前端本地运行、`npm ci`、`type-check` 与 `build` 支持 Node.js 20+；单测脚本使用 `.mts` 与 Node 内置 TypeScript 执行，需要 Node.js 24（Node 20 不支持 `--test` 的 glob 展开，也无法直接执行 `.mts`）。

本机已分别验收：Node.js 20.19.5 下 `npm ci`、`npm run type-check`、`npm run build` 全部通过；Node.js 24.13.1 下 `npm test` 42 项全部通过。

## 目录

| 路径 | 作用 |
|---|---|
| `backend/app` | FastAPI 应用、模型、服务与 API |
| `backend/alembic` | 数据库迁移 |
| `backend/tests` | 后端回归测试 |
| `frontend/app` | Next.js 页面 |
| `frontend/components` | 工作台组件 |
| `frontend/lib` | API 客户端与前端工具 |
| `.venv/` | 本地 Python 解释器与依赖（不提交） |
| `logs/launcher/` | 一键启动脚本的运行日志（不提交） |
| `start-simple.bat` | Windows 本地一键启动 |
| `docker-compose.yml` | 可选依赖（PostgreSQL / Redis / RSSHub） |

## 外部集成边界

AI 生成、微信草稿同步、图片生成、RSSHub 抓取需要各自的账号、网络或密钥。未配置时，本地工作台、登录、文章管理、迁移与静态页面仍可运行；相关生成/同步接口会返回明确的配置或连接错误，不会伪造成功。

## 部署要点

- 前端对外提供 HTTPS；后端只监听 loopback 或私有网络，不直接暴露 8000。
- 使用 Nginx 将 `/backend-api/` 反代到后端，并传递 `Host`、`X-Forwarded-For`、`X-Forwarded-Proto`。
- 生产设置 `DEBUG=false`、`ADMIN_SESSION_SECURE=true`，并通过进程环境变量或凭据管理器提供强密码与随机 Session 密钥。
- 多 worker / 多人部署时使用 PostgreSQL + Redis + ARQ Worker；单人本地保持默认单进程即可。
