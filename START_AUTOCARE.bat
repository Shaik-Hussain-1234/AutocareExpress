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
    echo Creating Python 3.11 virtual environment...
    py -3.11 -m venv venv
    if errorlevel 1 (
        echo [ERROR] Install Python 3.11 from python.org and retry.
        pause
        exit /b 1
    )
)

venv\Scripts\python.exe -c "import flask, flask_sqlalchemy, flask_migrate, flask_wtf, flask_limiter, cv2, sklearn, razorpay, dotenv, reportlab, requests, bcrypt" >nul 2>&1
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
echo Checking if AutoCare Express is already running on port 5000...
powershell -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5000/health' -TimeoutSec 2 -UseBasicParsing; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if %errorlevel%==0 (
    echo AutoCare Express is already running at http://localhost:5000
    start "" "http://localhost:5000"
    exit /b 0
)

echo Starting AutoCare Express Flask Server...
start "AutoCare Express Server" cmd /k "cd /d "%~dp0" && venv\Scripts\python.exe app.py"

echo Waiting for health check on http://127.0.0.1:5000/health ...
set /a tries=0
:waitloop
set /a tries+=1
if %tries% gtr 60 (
    echo [ERROR] Server did not respond in time. Check the AutoCare Express Server window for errors.
    pause
    exit /b 1
)
timeout /t 1 /nobreak >nul
powershell -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:5000/health' -TimeoutSec 2 -UseBasicParsing; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if %errorlevel% neq 0 goto waitloop

echo Server is healthy! Opening http://localhost:5000 ...
start "" "http://localhost:5000"
exit /b 0
