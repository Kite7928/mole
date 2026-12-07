@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

echo ==========================================
echo    启星 - 本地一键启动（SQLite，无需 Docker）
echo ==========================================
echo.

if not exist "backend\app\main.py" (
    echo [失败] 未找到 backend\app\main.py
    pause
    exit /b 1
)
if not exist "frontend\package.json" (
    echo [失败] 未找到 frontend\package.json
    pause
    exit /b 1
)
if not exist ".env" (
    echo [提示] 未找到 .env，请先复制 .env.example 为 .env 并填写管理员信息
    pause
    exit /b 1
)

rem 优先使用 PATH 中的 python，缺失时回退到 Windows 启动器 py
set "PYTHON=python"
%PYTHON% --version >nul 2>&1
if errorlevel 1 set "PYTHON=py"
%PYTHON% --version >nul 2>&1
if errorlevel 1 (
    echo [失败] 未找到 Python，请先安装并加入 PATH
    pause
    exit /b 1
)

node --version >nul 2>&1
if errorlevel 1 (
    echo [失败] 未找到 Node.js
    pause
    exit /b 1
)

echo [1/3] 检查 Python 与 Node...
%PYTHON% --version
node --version
echo.

echo [2/3] 释放 8000 / 3000 端口占用...
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":3000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>&1
)
echo.

echo [3/3] 启动后端与前端...
echo [后端] 先执行数据库迁移，再启动 8000 端口
start "启星-后端-8000" /D "%~dp0backend" cmd /k "%PYTHON% -m alembic -c alembic.ini upgrade head && %PYTHON% -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload || (echo [失败] 后端启动失败 & pause)"
echo [前端] 启动 3000 端口
start "启星-前端-3000" /D "%~dp0frontend" cmd /k "npm run dev || (echo [失败] 前端启动失败 & pause)"
echo.

echo 已在新窗口启动后端与前端。
echo   前端页面：http://127.0.0.1:3000/login
echo   接口文档：http://127.0.0.1:8000/docs
echo.
echo 未启动 Redis 时，热点抓取自动使用进程内定时任务。
echo 关闭对应的命令行窗口即可停止服务。
timeout /t 5 >nul
exit /b 0
