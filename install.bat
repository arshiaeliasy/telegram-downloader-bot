@echo off
REM ============================================================
REM  نصب ربات دانلودر تلگرام (ویندوز)
REM  این فایل: محیط مجازی می‌سازد، pip را نصب می‌کند،
REM  وابستگی‌ها را نصب می‌کند و ffmpeg قابل‌حمل را می‌آورد.
REM ============================================================
chcp 65001 >nul
cd /d "%~dp0"

echo [*] بررسی پایتون...
python --version >nul 2>&1
if errorlevel 1 (
    echo [!] پایتون پیدا نشد. از python.org نسخه 3.10 یا بالاتر را نصب کنید.
    pause
    exit /b 1
)

echo.
echo === مرحله ۱: نصب کتابخانه‌های پایتون ===
python bootstrap.py
if errorlevel 1 (
    echo.
    echo [!] نصب ناموفق بود. متن خطای بالا را بررسی کنید.
    pause
    exit /b 1
)

echo.
echo === مرحله ۲: نصب ffmpeg قابل‌حمل ===
"venv\Scripts\python.exe" tools_setup.py

echo.
echo === مرحله ۳: بررسی سلامت ===
"venv\Scripts\python.exe" check_setup.py

echo.
echo ============================================================
echo   نصب تمام شد.
echo   حالا فایل .env را باز کنید، BOT_TOKEN و ADMIN_IDS را
echo   وارد کنید و سپس run.bat را اجرا کنید.
echo ============================================================
pause
