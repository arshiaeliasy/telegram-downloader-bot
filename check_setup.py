"""بررسی سلامت نصب و پیکربندی.

اجرا:
    python check_setup.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

OK = "  [OK]  "
BAD = "  [!!]  "
WARN = "  [~]   "

problems = 0
warnings = 0


def ok(text: str) -> None:
    print(f"{OK}{text}")


def bad(text: str) -> None:
    global problems
    problems += 1
    print(f"{BAD}{text}")


def warn(text: str) -> None:
    global warnings
    warnings += 1
    print(f"{WARN}{text}")


def main() -> int:
    print("=" * 60)
    print("  بررسی راه‌اندازی ربات دانلودر تلگرام")
    print("=" * 60)

    # --- نسخه پایتون ---
    print("\n[ محیط پایتون ]")
    major, minor = sys.version_info[:2]
    if (major, minor) >= (3, 10):
        ok(f"Python {major}.{minor}.{sys.version_info[2]}")
    else:
        bad(f"Python {major}.{minor} — حداقل 3.10 لازم است")

    # --- کتابخانه‌ها ---
    print("\n[ کتابخانه‌ها ]")
    try:
        import telegram

        ok(f"python-telegram-bot {telegram.__version__}")
    except ImportError:
        bad("python-telegram-bot نصب نیست → pip install -r requirements.txt")

    try:
        import yt_dlp

        ok(f"yt-dlp {yt_dlp.version.__version__}")
    except ImportError:
        bad("yt-dlp نصب نیست → pip install -r requirements.txt")

    try:
        import dotenv  # noqa: F401

        ok("python-dotenv")
    except ImportError:
        bad("python-dotenv نصب نیست")

    # --- ffmpeg ---
    print("\n[ ابزارهای جانبی ]")
    try:
        from bot import ffmpeg_locator

        ffmpeg = ffmpeg_locator.ffmpeg_path()
        ffprobe = ffmpeg_locator.ffprobe_path()

        if ffmpeg:
            ok(f"ffmpeg ({ffmpeg_locator.describe()}): {ffmpeg}")
        else:
            warn("ffmpeg پیدا نشد — ادغام ویدئو+صدا و ساخت MP3 کار نمی‌کند")
            print("        نصب:  apt install -y ffmpeg   یا   pip install imageio-ffmpeg")
            print("        روی ویندوز:  python tools_setup.py")

        if ffprobe:
            ok(f"ffprobe: {ffprobe}")
        else:
            warn("ffprobe نیست — مشخصات ویدئو خوانده نمی‌شود (تلگرام خودش تشخیص می‌دهد)")

        if ffmpeg and ffmpeg_locator.available():
            ok("ffmpeg قابل اجرا است")
    except Exception as exc:  # noqa: BLE001
        warn(f"بررسی ffmpeg ناموفق: {exc}")

    # --- فایل .env ---
    print("\n[ پیکربندی ]")
    env_file = BASE / ".env"
    from bot.config import settings, validate

    has_env_token = bool(settings.bot_token) and not settings.bot_token.startswith("123456789:")
    if env_file.exists():
        ok("فایل .env موجود است")
    elif has_env_token:
        # روی هاست، متغیرها در پنل تنظیم می‌شوند و .env لازم نیست
        ok("متغیرهای محیطی تنظیم شده‌اند (بدون .env) — روی سرور درست است")
    else:
        bad("فایل .env موجود نیست → از .env.example کپی کنید")
        print("        دستور:  copy .env.example .env")

    errors = validate()
    if errors:
        for e in errors:
            bad(e)
    else:
        ok(f"توکن ربات تنظیم شده (…{settings.bot_token[-6:]})")
        ok(f"ادمین‌ها: {settings.admin_ids}")

    for label, raw, platform in (
        ("اینستاگرام", settings.instagram_cookies_file, "instagram"),
        ("یوتیوب", settings.youtube_cookies_file, "youtube"),
    ):
        if not raw:
            continue
        resolved = settings.cookies_path_for(platform)
        if resolved is None:
            warn(
                f"فایل کوکی {label} پیدا نشد: {raw}\n"
                "        بدون کوکی، برخی محتواها قابل دانلود نیستند"
            )
        else:
            ok(f"فایل کوکی {label}: {resolved}")

    if settings.proxy_url:
        ok(f"پروکسی: {settings.proxy_url}")

    # --- ساختار پروژه ---
    print("\n[ ساختار پروژه ]")
    required = [
        "main.py",
        "requirements.txt",
        "bot/config.py",
        "bot/database.py",
        "bot/context.py",
        "bot/keyboards.py",
        "bot/utils.py",
        "bot/ffmpeg_locator.py",
        "bot/handlers/commands.py",
        "bot/handlers/media.py",
        "bot/handlers/admin.py",
        "bot/services/downloader.py",
        "bot/services/filesender.py",
        "bot/services/groups.py",
    ]
    optional = [
        "bootstrap.py",
        "tools_setup.py",
        ".env.example",
        "tests/test_units.py",
    ]
    missing_optional = [rel for rel in optional if not (BASE / rel).exists()]
    if missing_optional:
        warn("فایل‌های نصب و تست اینجا نیستند (روی سرور طبیعی است): " + ", ".join(missing_optional))

    for rel in required:
        if (BASE / rel).exists():
            ok(rel)
        else:
            bad(f"فایل گم‌شده: {rel}")

    # --- import کل پروژه ---
    print("\n[ بارگذاری ماژول‌ها ]")
    try:
        import bot.handlers.admin  # noqa: F401
        import bot.handlers.commands  # noqa: F401
        import bot.handlers.media  # noqa: F401
        import bot.services.downloader  # noqa: F401
        import bot.services.filesender  # noqa: F401

        ok("همه ماژول‌ها بدون خطا import شدند")
    except Exception as exc:  # noqa: BLE001
        bad(f"خطا در import: {exc}")

    # --- نتیجه ---
    print("\n" + "=" * 60)
    if problems == 0:
        print(f"  ✅ آماده اجرا!  (هشدارها: {warnings})")
        print("  اجرا:  run.bat   یا   python main.py")
    else:
        print(f"  ❌ {problems} مشکل باید رفع شود. (هشدارها: {warnings})")
    print("=" * 60)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
