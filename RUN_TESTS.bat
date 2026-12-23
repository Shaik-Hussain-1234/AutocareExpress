@echo off
cd /d "%~dp0"

echo ==================================================
echo   AutoCare Express - Automated Test Runner
echo ==================================================

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found at venv\Scripts\python.exe
    pause
    exit /b 1
)

echo Running pip check...
venv\Scripts\python.exe -m pip check
if %errorlevel% neq 0 (
    echo [WARNING] pip check reported issues.
)

echo.
echo Running pytest suite...
venv\Scripts\python.exe -m pytest -v
set TEST_EXIT=%errorlevel%

echo.
if %TEST_EXIT%==0 (
    echo [SUCCESS] All automated tests passed!
) else (
    echo [FAILED] Some tests failed. Review output above.
)
pause
exit /b %TEST_EXIT%
