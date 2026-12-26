@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==================================================
echo   AutoCare Express - Local Startup Launcher
echo ==================================================

if not exist "app.py" (
    echo [ERROR] app.py not found in %cd%
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    py -3.12 -m venv venv
    if errorlevel 1 py -3.11 -m venv venv
    if errorlevel 1 (
        echo [ERROR] Install Python 3.12 or 3.11 from python.org and retry.
        pause
        exit /b 1
    )
)

venv\Scripts\python.exe -c "import flask, flask_sqlalchemy, flask_migrate, flask_wtf, flask_limiter, cv2, sklearn, razorpay, dotenv, reportlab, requests, bcrypt; assert sklearn.__version__ == '1.8.0'" >nul 2>&1
if errorlevel 1 (
    echo Installing core project dependencies...
    venv\Scripts\python.exe -m pip install -r requirements-local.txt
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. Check your internet and Python version.
        pause
        exit /b 1
    )
)
set "FLASK_ENV=development"
set "LOCAL_DEMO_MODE=true"
set "SCHEDULER_ENABLED=true"
set "ALLOW_OFFLINE_PAYMENTS=false"
set "PORT=5001"
echo Build autocare-20261226-r3 -- using port 5001 to avoid the older port 5000 server.
echo Checking whether port 5001 is already occupied...
powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort 5001 -State Listen -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 (
    echo [ERROR] Port 5001 is already in use. Close the existing server window and retry.
    echo Do not keep using an old browser tab on port 5000.
    pause
    exit /b 1
)
echo Starting AutoCare Express Flask Server...
start "AutoCare Express - build r3" /D "%cd%" cmd /k "venv\Scripts\python.exe app.py"
echo Waiting for updated build health check at http://127.0.0.1:5001/health ...
set /a tries=0
:waitloop
set /a tries+=1
if %tries% gtr 60 (
    echo [ERROR] The correct build did not respond in time. Check the server window for errors.
    pause
    exit /b 1
)
timeout /t 1 /nobreak >nul
powershell -NoProfile -Command "try { $r=Invoke-RestMethod -Uri 'http://127.0.0.1:5001/health' -TimeoutSec 2; if ($r.status -eq 'healthy' -and $r.build -eq 'autocare-20261226-r3') { exit 0 } else { exit 1 } } catch { exit 1 }"
if %errorlevel% neq 0 goto waitloop
echo New build healthy! Opening http://localhost:5001 ...
start "" "http://localhost:5001"
exit /b 0
