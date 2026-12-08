@echo off
rem 本文件必须以系统 ANSI（简体中文为 GBK/CP936）保存：cmd 解析 UTF-8 中文批处理会出现行错位。
chcp 936 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "APP_ROOT=%~dp0"
set "VENV_DIR=%APP_ROOT%.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "LOG_DIR=%APP_ROOT%logs\launcher"
set "REQ_MARKER=%VENV_DIR%\.requirements.sha256"
set "PREFLIGHT_FILE=%LOG_DIR%\preflight.txt"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=3000"
if defined GZH_BACKEND_PORT set "BACKEND_PORT=%GZH_BACKEND_PORT%"
if defined GZH_FRONTEND_PORT set "FRONTEND_PORT=%GZH_FRONTEND_PORT%"
set "NEXT_BIN=%APP_ROOT%frontend\node_modules\next\dist\bin\next"
set "NEXT_TELEMETRY_DISABLED=1"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>&1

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

set "NODE_MAJOR="
for /f "tokens=1 delims=." %%a in ('node -p "process.versions.node" 2^>nul') do set "NODE_MAJOR=%%a"
if not defined NODE_MAJOR (
    call :fail "未找到 Node.js，请安装 Node.js 20+ 并加入 PATH"
    exit /b 1
)
if %NODE_MAJOR% LSS 20 (
    call :fail "Node.js 版本过低（当前 v%NODE_MAJOR%），需要 Node.js 20+"
    exit /b 1
)

if exist "%VENV_PY%" goto :venv_ready
echo [1/5] 创建应用专用 venv：%VENV_DIR%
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
%PY_LAUNCHER% -m venv "%VENV_DIR%"
if errorlevel 1 (
    call :fail "创建 venv 失败（%VENV_DIR%）"
    exit /b 1
)
goto :preflight
:venv_ready
echo [1/5] 复用应用专用 venv

:preflight
set "REQ_HASH="
set "REQ_CHANGED=1"
set "DB_AT_HEAD=0"
set "ADMIN_EXISTS=0"
set "FRONTEND_BUILD_FRESH=0"
set "SESSION_SECRET="
if not exist "%VENV_PY%" goto :skip_preflight
"%VENV_PY%" "%APP_ROOT%backend\scripts\launcher_preflight.py" --root "%APP_ROOT%." --backend "%APP_ROOT%backend" --frontend "%APP_ROOT%frontend" --marker "%REQ_MARKER%" > "%PREFLIGHT_FILE%" 2>nul
for /f "usebackq tokens=1,2 delims==" %%a in ("%PREFLIGHT_FILE%") do set "%%a=%%b"
:skip_preflight

if defined ADMIN_INITIAL_PASSWORD goto :admin_ready
if "%ADMIN_EXISTS%"=="1" (
    echo [初始化] 管理员已存在，跳过初始密码输入
    set "ADMIN_INITIAL_PASSWORD=__admin_already_initialized__"
    goto :admin_ready
)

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
if not defined ADMIN_USERNAME set "ADMIN_USERNAME=admin"
if not defined ADMIN_SESSION_SECRET (
    if defined SESSION_SECRET (
        set "ADMIN_SESSION_SECRET=!SESSION_SECRET!"
    ) else (
        for /f "delims=" %%s in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString()+[guid]::NewGuid().ToString()"') do set "ADMIN_SESSION_SECRET=%%s"
    )
)
set "SESSION_SECRET="
if not defined ADMIN_SESSION_SECRET (
    call :fail "无法生成管理员会话密钥"
    exit /b 1
)

set "REQ_INSTALL_FAILED="
if "%REQ_CHANGED%"=="1" (
    echo [2/5] 安装/校验后端依赖...
    "%VENV_PY%" -m pip install -r "%APP_ROOT%backend\requirements.txt"
    if errorlevel 1 (
        set "REQ_INSTALL_FAILED=1"
    ) else (
        if defined REQ_HASH echo %REQ_HASH%>"%REQ_MARKER%"
    )
) else (
    echo [2/5] 后端依赖未变化，跳过安装
)
if defined REQ_INSTALL_FAILED (
    call :fail "后端依赖安装失败，请检查网络或 requirements.txt"
    exit /b 1
)

set "FRONTEND_DEPS_INSTALLED=0"
if exist "%NEXT_BIN%" (
    echo [3/5] 前端依赖已就绪
    goto :frontend_ready
)
where npm >nul 2>&1
if errorlevel 1 (
    call :fail "未找到 npm，请确认 Node.js 安装完整"
    exit /b 1
)
echo [3/5] 安装前端依赖（npm ci）...
pushd "%APP_ROOT%frontend"
call npm ci
if errorlevel 1 (
    popd
    call :fail "前端依赖安装失败（npm ci），请检查网络或 package-lock.json"
    exit /b 1
)
popd
set "FRONTEND_DEPS_INSTALLED=1"
:frontend_ready
if "%FRONTEND_DEPS_INSTALLED%"=="1" call :build_frontend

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

if "%DB_AT_HEAD%"=="1" (
    echo [4/5] 数据库结构已是最新，跳过迁移
    goto :migration_ready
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
:migration_ready

echo [5/5] 启动后端与前端...
echo 将打开后端与前端两个服务窗口，请保持它们打开；关闭窗口即停止对应服务。
set "FRONTEND_MODE=dev"
set "FRONTEND_MODE_LABEL=开发模式（首次编译需数秒）"
if "%FRONTEND_BUILD_FRESH%"=="1" (
    set "FRONTEND_MODE=start"
    set "FRONTEND_MODE_LABEL=已构建产物（秒开）"
) else (
    echo [提示] 前端源码有更新，使用开发模式；重新执行前端 build 可恢复秒开。
)
echo 前端启动方式：%FRONTEND_MODE_LABEL%
ver >nul
start "启星-后端-%BACKEND_PORT%" /D "%APP_ROOT%backend" cmd /c ""%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port %BACKEND_PORT% > "%LOG_DIR%\backend.log" 2>&1"
if errorlevel 1 (
    call :fail "无法打开后端启动窗口"
    exit /b 1
)
ver >nul
start "启星-前端-%FRONTEND_PORT%" /D "%APP_ROOT%frontend" cmd /c "node "%NEXT_BIN%" %FRONTEND_MODE% -p %FRONTEND_PORT% > "%LOG_DIR%\frontend.log" 2>&1"
if errorlevel 1 (
    call :fail "无法打开前端启动窗口"
    exit /b 1
)

echo 等待后端就绪...
call :wait_http "http://127.0.0.1:%BACKEND_PORT%/api/health/" 240
if errorlevel 1 (
    call :fail "后端未在 240 秒内就绪，查看日志：%LOG_DIR%\backend.log"
    exit /b 1
)

echo 等待前端就绪（首次启动需要编译页面）...
call :wait_http "http://127.0.0.1:%FRONTEND_PORT%/login" 240
if errorlevel 1 (
    call :fail "前端未在 240 秒内就绪，查看日志：%LOG_DIR%\frontend.log"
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

:build_frontend
echo [3/5] 构建前端生产包（仅首次或依赖更新后执行，约 30-60 秒）...
pushd "%APP_ROOT%frontend"
node "%NEXT_BIN%" build > "%LOG_DIR%\frontend-build.log" 2>&1
if errorlevel 1 (
    popd
    echo [警告] 前端生产构建失败，将使用开发模式启动；日志：%LOG_DIR%\frontend-build.log
    exit /b 0
)
popd
set "FRONTEND_BUILD_FRESH=1"
exit /b 0

:wait_http
"%VENV_PY%" "%APP_ROOT%backend\scripts\wait_http.py" "%~1" --timeout %~2
if errorlevel 1 exit /b 1
echo 已就绪
exit /b 0

:port_busy
netstat -ano | findstr /R /C:":%~1 .*LISTENING" >nul 2>&1
exit /b %errorlevel%

:fail
echo.
echo [失败] %~1
if not defined GZH_NO_PAUSE pause >nul
exit /b 1
