#!/usr/bin/env bash
# ============================================================
#  نصب ربات دانلودر تلگرام (لینوکس / مک)
# ============================================================
set -e
cd "$(dirname "$0")"

echo "[*] بررسی پایتون..."
python3 --version

echo
echo "=== مرحله ۱: نصب کتابخانه‌های پایتون ==="
python3 bootstrap.py

echo
echo "=== مرحله ۲: بررسی ffmpeg ==="
if command -v ffmpeg >/dev/null 2>&1; then
    echo "[OK] ffmpeg نصب است: $(command -v ffmpeg)"
else
    echo "[!] ffmpeg نصب نیست. نصب کنید:"
    echo "      Ubuntu/Debian:  sudo apt install ffmpeg"
    echo "      macOS:          brew install ffmpeg"
fi

echo
echo "=== مرحله ۳: بررسی سلامت ==="
venv/bin/python check_setup.py || true

echo
echo "============================================================"
echo "  نصب تمام شد. توکن را در فایل .env بگذارید و اجرا کنید:"
echo "      ./run.sh"
echo "============================================================"
