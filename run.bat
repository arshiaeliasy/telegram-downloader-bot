@echo off
REM ============================================================
REM  اجرای ربات دانلودر تلگرام (ویندوز)
REM ============================================================
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [!] محیط مجازی پیدا نشد. ابتدا install.bat را اجرا کنید.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [!] فایل .env پیدا نشد.
    echo     آن را از .env.example بسازید و توکن ربات را وارد کنید.
    pause
    exit /b 1
)

echo [*] در حال اجرای ربات... (برای توقف Ctrl+C)
"venv\Scripts\python.exe" main.py
pause
