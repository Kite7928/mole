@echo off
rem 本文件必须以系统 ANSI（简体中文为 GBK/CP936）保存：cmd 解析 UTF-8 中文批处理会出现行错位。
chcp 936 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "APP_ROOT=%~dp0"
set "VENV_DIR=%APP_ROOT%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "LOG_DIR=%APP_ROOT%logs\launcher"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=3000"

if not defined ADMIN_INITIAL_PASSWORD goto :bootstrap_admin
if not defined ADMIN_SESSION_SECRET goto :bootstrap_admin
goto :admin_ready

:bootstrap_admin
set "GZH_LAUNCHER_PATH=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $needPw=[string]::IsNullOrWhiteSpace($env:ADMIN_INITIAL_PASSWORD); if ($needPw -and [Console]::IsInputRedirected) { Write-Host '[失败] 非交互环境缺少 ADMIN_INITIAL_PASSWORD，无法提示输入。请预先设置该环境变量后重试。'; exit 2 }; if ($needPw) { $sec=Read-Host -AsSecureString -Prompt '管理员初始密码'; $pw=[Net.NetworkCredential]::new('', $sec).Password; if ([string]::IsNullOrWhiteSpace($pw)) { Write-Host '[失败] 管理员初始密码不能为空。'; exit 1 }; $env:ADMIN_INITIAL_PASSWORD=$pw }; if ([string]::IsNullOrWhiteSpace($env:ADMIN_SESSION_SECRET)) { $env:ADMIN_SESSION_SECRET=[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'); Write-Host '[初始化] 已自动生成管理员会话密钥（仅本次进程环境）。' }; $q=[char]34; & cmd.exe /c ($q+$q+$env:GZH_LAUNCHER_PATH+$q+$q); if ($LASTEXITCODE -ne 0) { exit 3 }; exit 0"
set "BOOTSTRAP_RC=%errorlevel%"
set "GZH_LAUNCHER_PATH="
if "%BOOTSTRAP_RC%"=="3" exit /b 1
if "%BOOTSTRAP_RC%"=="2" (
    echo [失败] 非交互环境无法提示管理员初始密码，服务未启动。
    exit /b 1
)
if not "%BOOTSTRAP_RC%"=="0" (
    call :fail "管理员初始化未完成，服务未启动"
    exit /b 1
)
exit /b 0

:admin_ready
set "GZH_LAUNCHER_PATH="
if not defined ADMIN_USERNAME set "ADMIN_USERNAME=admin"

echo ==========================================
echo    启星 - 本地启动（SQLite，无需 Docker）
echo ==========================================
echo.

if not exist "%APP_ROOT%backend\app\main.py" (
    call :fail "未找到 backend\app\main.py"
    exit /b 1
)
if not exist "%APP_ROOT%frontend\package.json" (
    call :fail "未找到 frontend\package.json"
    exit /b 1
)
if not exist "%APP_ROOT%.env.example" (
    call :fail "未找到 .env.example"
    exit /b 1
)

if not exist "%APP_ROOT%.env" (
    echo [初始化] 未找到 .env，从 .env.example 生成（仅非秘密配置）...
    copy /y "%APP_ROOT%.env.example" "%APP_ROOT%.env" >nul
    if errorlevel 1 (
        call :fail "生成 .env 失败"
        exit /b 1
    )
)

set "PY_LAUNCHER="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY_LAUNCHER=py -3"
if not defined PY_LAUNCHER (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_LAUNCHER=python"
)
if not defined PY_LAUNCHER (
    call :fail "未找到 Python 3.10+，请安装并加入 PATH"
    exit /b 1
)

node --version >nul 2>&1
if errorlevel 1 (
    call :fail "未找到 Node.js，请安装 Node.js 20+ 并加入 PATH"
    exit /b 1
)
call npm --version >nul 2>&1
if errorlevel 1 (
    call :fail "未找到 npm，请确认 Node.js 安装完整"
    exit /b 1
)
set "NODE_MAJOR="
for /f "tokens=1 delims=v." %%a in ('node --version 2^>nul') do set "NODE_MAJOR=%%a"
if not defined NODE_MAJOR (
    call :fail "无法读取 Node.js 版本"
    exit /b 1
)
if %NODE_MAJOR% LSS 20 (
    call :fail "Node.js 版本过低（当前 v%NODE_MAJOR%），需要 Node.js 20+"
    exit /b 1
)

where curl.exe >nul 2>&1
if errorlevel 1 (
    call :fail "未找到 curl.exe，无法验证服务是否就绪"
    exit /b 1
)

if not exist "%VENV_PY%" (
    echo [1/5] 创建应用专用 venv：%VENV_DIR%
    %PY_LAUNCHER% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        call :fail "创建 venv 失败（%VENV_DIR%）"
        exit /b 1
    )
) else (
    echo [1/5] 复用应用专用 venv：%VENV_DIR%
)

echo [2/5] 安装/校验 venv 后端依赖...
"%VENV_PY%" -m pip install -r "%APP_ROOT%backend\requirements.txt"
if errorlevel 1 (
    call :fail "后端依赖安装失败，请检查网络或 requirements.txt"
    exit /b 1
)

if not exist "%APP_ROOT%frontend\node_modules\.bin\next.cmd" (
    echo [3/5] 安装前端依赖（npm ci）...
    pushd "%APP_ROOT%frontend"
    call npm ci
    if errorlevel 1 (
        popd
        call :fail "前端依赖安装失败（npm ci），请检查网络或 package-lock.json"
        exit /b 1
    )
    popd
) else (
    echo [3/5] 前端依赖已就绪
)

call :port_busy %BACKEND_PORT%
if not errorlevel 1 (
    call :fail "端口 %BACKEND_PORT% 已被占用。请先停止占用该端口的应用；本脚本不会结束其他进程。"
    exit /b 1
)
call :port_busy %FRONTEND_PORT%
if not errorlevel 1 (
    call :fail "端口 %FRONTEND_PORT% 已被占用。请先停止占用该端口的应用；本脚本不会结束其他进程。"
    exit /b 1
)

echo [4/5] 执行数据库迁移...
pushd "%APP_ROOT%backend"
"%VENV_PY%" -m alembic -c alembic.ini upgrade head
if errorlevel 1 (
    popd
    call :fail "数据库迁移失败，请查看上方 alembic 错误"
    exit /b 1
)
popd

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
if errorlevel 1 (
    call :fail "无法创建日志目录：%LOG_DIR%"
    exit /b 1
)

echo [5/5] 启动后端与前端...
echo 将打开后端与前端两个服务窗口，请保持它们打开；关闭窗口即停止对应服务。
echo 前端首次启动需要编译页面，通常 20-60 秒，窗口暂时没有新输出不是卡死。
start "启星-后端-%BACKEND_PORT%" /D "%APP_ROOT%backend" cmd /c ""%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port %BACKEND_PORT% > "%LOG_DIR%\backend.log" 2>&1"
if errorlevel 1 (
    call :fail "无法打开后端启动窗口"
    exit /b 1
)

echo 等待后端健康检查（最多 60 次尝试，每次约 3 秒）...
call :wait_http "http://127.0.0.1:%BACKEND_PORT%/api/health/" 60
if errorlevel 1 (
    call :fail "后端 60 次尝试内未就绪，查看日志：%LOG_DIR%\backend.log"
    exit /b 1
)

start "启星-前端-%FRONTEND_PORT%" /D "%APP_ROOT%frontend" cmd /c "npm run dev > "%LOG_DIR%\frontend.log" 2>&1"
if errorlevel 1 (
    call :fail "无法打开前端启动窗口"
    exit /b 1
)

echo 等待前端页面就绪（最多 120 次尝试）。首次启动需要编译页面，通常 20-60 秒。
call :wait_http "http://127.0.0.1:%FRONTEND_PORT%/login" 120
if errorlevel 1 (
    call :fail "前端 120 次尝试内未就绪，查看日志：%LOG_DIR%\frontend.log"
    exit /b 1
)

echo.
echo 启动完成
echo   前端页面：http://127.0.0.1:%FRONTEND_PORT%/login
echo   接口文档：http://127.0.0.1:%BACKEND_PORT%/docs
echo   后端解释器：%VENV_PY%
echo   运行日志：%LOG_DIR%
echo.
echo 关闭对应的命令行窗口即可停止服务。
if not defined GZH_NO_PAUSE (
    echo.
    echo 服务已在各自的窗口中运行。按任意键关闭本启动窗口...
    pause >nul
)
exit /b 0

:wait_http
set "WAIT_URL=%~1"
set "WAIT_MAX=%~2"
set /a WAIT_TRIES=0
set /a WAIT_DOTS=0
:wait_http_loop
curl.exe -s -f --max-time 2 -o NUL "%WAIT_URL%" >nul 2>&1
if not errorlevel 1 (
    echo.
    exit /b 0
)
set /a WAIT_TRIES+=1
set /a WAIT_DOTS+=1
<nul set /p "=."
if !WAIT_DOTS! GEQ 20 (
    echo.
    set /a WAIT_DOTS=0
)
if !WAIT_TRIES! GEQ %WAIT_MAX% (
    echo.
    exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto :wait_http_loop

:port_busy
netstat -ano | findstr /R /C:":%~1 .*LISTENING" >nul 2>&1
exit /b %errorlevel%

:fail
echo.
echo [失败] %~1
if not defined GZH_NO_PAUSE pause >nul
exit /b 1
