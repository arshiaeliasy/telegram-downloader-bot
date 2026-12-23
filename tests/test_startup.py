"""تست راه‌اندازی ربات بدون توکن واقعی.

بررسی می‌کند که کل برنامه ساخته می‌شود، هندلرها ثبت می‌شوند و مسیر
اتصال به تلگرام تا مرحله شبکه پیش می‌رود. توکن آزمایشی نامعتبر است،
پس انتظار داریم تلگرام خطای InvalidToken بدهد — همین یعنی کد سالم است.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import os  # noqa: E402

os.environ.setdefault("BOT_TOKEN", "123456789:TESTTOKEN")
os.environ.setdefault("ADMIN_IDS", "123456789")

FAILED = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global FAILED
    if condition:
        print(f"  [OK]   {label}")
    else:
        FAILED += 1
        print(f"  [FAIL] {label} {detail}")


def main() -> int:
    print("== ساخت برنامه ربات ==")

    # main.py هنگام import، validate() را اجرا نمی‌کند (فقط در main())
    import main as app_module

    application = app_module.build_application()
    check("Application ساخته شد", application is not None)

    handlers = application.handlers[0]
    count = len(handlers)
    check(f"تعداد هندلرهای ثبت‌شده ({count})", count >= 15, f"→ {count}")

    # بررسی حضور هندلرهای کلیدی
    from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler

    commands = {
        next(iter(h.commands)) if getattr(h, "commands", None) else None
        for h in handlers
        if isinstance(h, CommandHandler)
    }
    for name in (
        "start", "help", "stats", "groups", "cancel", "id",
        "admin", "astats", "broadcast",
    ):
        check(f"دستور /{name} ثبت شده", name in commands, f"→ {sorted(c for c in commands if c)}")

    callbacks = [h for h in handlers if isinstance(h, CallbackQueryHandler)]
    check("هندلر دکمه‌های شیشه‌ای", len(callbacks) >= 3, f"→ {len(callbacks)}")

    patterns = {getattr(h, "pattern", None) for h in callbacks}
    check(
        "هندلر کیفیت خصوصی",
        any(p is not None and p.pattern.startswith("^(dl") for p in patterns),
        f"→ {sorted(p.pattern for p in patterns if p)}",
    )
    check(
        "هندلر کیفیت گروه",
        any(p is not None and "gq" in p.pattern for p in patterns),
        f"→ {sorted(p.pattern for p in patterns if p)}",
    )

    messages = [h for h in handlers if isinstance(h, MessageHandler)]
    check("هندلر پیام‌های متنی", len(messages) >= 4, f"→ {len(messages)}")

    check("خطا-هندلر ثبت شده", len(application.error_handlers) >= 1)
    check("bot_data: db", "db" in application.bot_data)
    check("bot_data: ctx", "ctx" in application.bot_data)
    check("bot_data: settings", "settings" in application.bot_data)

    print("\n== دستورهای ربات ==")
    check("BotCommand تعریف شده", len(app_module.COMMANDS) >= 5)

    print("\n== اتصال به تلگرام (توکن آزمایشی) ==")

    async def try_connect() -> None:
        try:
            await application.bot.initialize()
            await application.bot.get_me()
            print("  [!!]   اتصال با توکن آزمایشی موفق شد؟ (غیرمنتظره)")
        except Exception as exc:  # noqa: BLE001
            name = type(exc).__name__
            if "InvalidToken" in name or "Unauthorized" in name or "Forbidden" in name:
                print(f"  [OK]   تلگرام پاسخ داد و توکن را رد کرد ({name}) — مسیر شبکه سالم است")
            elif "TimedOut" in name or "NetworkError" in name or "Connect" in name:
                print(f"  [~]   دسترسی شبکه برقرار نشد ({name}) — این محیط آفلاین است")
            else:
                print(f"  [~]   پاسخ غیرمنتظره: {name}: {exc}")

    asyncio.run(try_connect())

    print("\n" + ("=" * 45))
    print(f"  نتیجه: {'✅ موفق' if FAILED == 0 else f'❌ {FAILED} خطا'}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
