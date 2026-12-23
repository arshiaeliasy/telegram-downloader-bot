@echo off
REM ============================================================
REM  تنظیم توکن ربات و آیدی ادمین (ویندوز) - دوبار کلیک کنید
REM ============================================================
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [!] محیط مجازی پیدا نشد. ابتدا install.bat را اجرا کنید.
    pause
    exit /b 1
)

"venv\Scripts\python.exe" setup_config.py
pause