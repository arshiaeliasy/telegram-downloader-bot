@echo off
REM ============================================================
REM  بررسی سلامت نصب و تنظیمات (ویندوز) - دوبار کلیک کنید
REM ============================================================
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [!] محیط مجازی پیدا نشد. ابتدا install.bat را اجرا کنید.
    pause
    exit /b 1
)

set PYTHONIOENCODING=utf-8
"venv\Scripts\python.exe" check_setup.py
pause