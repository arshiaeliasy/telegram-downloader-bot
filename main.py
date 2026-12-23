"""نقطه ورود ربات دانلودر تلگرام."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# اجازه اجرای مستقیم: python main.py
sys.path.insert(0, str(Path(__file__).resolve().parent))

from telegram import BotCommand, Update  # noqa: E402
from telegram.ext import (  # noqa: E402
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.config import settings, validate  # noqa: E402
from bot.context import AppContext  # noqa: E402
from bot.database import Database  # noqa: E402
from bot.ffmpeg_locator import describe as ffmpeg_describe, ensure_on_path  # noqa: E402
from bot.handlers import admin, commands, media  # noqa: E402
from bot.keyboards import BTN_HELP, BTN_STATS, BTN_SUPPORT  # noqa: E402
from bot.services.filesender import sender  # noqa: E402

logger = logging.getLogger("bot")

COMMANDS = [
    BotCommand("start", "شروع و معرفی ربات"),
    BotCommand("help", "راهنمای استفاده"),
    BotCommand("stats", "آمار شخصی و سهمیه امروز"),
    BotCommand("groups", "وضعیت و تنظیمات کار در گروه"),
    BotCommand("cancel", "لغو عملیات جاری"),
    BotCommand("id", "نمایش آیدی عددی من"),
]


def setup_logging() -> None:
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, settings.log_level, logging.INFO)
    ensure_on_path()

    # کنسول ویندوز ممکن است UTF-8 نباشد؛ متن فارسی را امن کن
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)

    file_handler = logging.FileHandler(
        settings.logs_dir / "bot.log", encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    logging.basicConfig(level=level, handlers=[console, file_handler], force=True)

    # لاگ‌های پرحجم کتابخانه‌ها را کم کن
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext.Updater").setLevel(logging.INFO)
    logging.getLogger("yt_dlp").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands(COMMANDS)
    me = await application.bot.get_me()
    logger.info("ربات متصل شد: @%s (id=%s)", me.username, me.id)

    can_read_all = getattr(me, "can_read_all_group_messages", None)
    if can_read_all is False:
        logger.warning(
            "حالت حریم خصوصی گروه روشن است؛ ربات لینک‌های معمولی گروه را نمی‌بیند."
        )
        logger.warning(
            "رفع: @BotFather → /mybots → Bot Settings → Group Privacy → Turn off"
        )
    elif can_read_all is True:
        logger.info("ربات همه پیام‌های گروه را می‌بیند ✅")

    if not sender.ffmpeg_available:
        logger.warning(
            "ffmpeg پیدا نشد. برای ادغام ویدئو+صدا و ساخت MP3 لازم است: "
            "apt install -y ffmpeg   یا   pip install imageio-ffmpeg"
        )
    else:
        logger.info("ffmpeg: %s", ffmpeg_describe())
    settings_obj = application.bot_data.get("settings")
    if settings_obj is not None and settings_obj.group_auto_download:
        logger.info(
            "دانلود خودکار در گروه فعال است (کیفیت: %s، ضد اسپم: %ss)",
            settings_obj.group_auto_quality,
            settings_obj.group_cooldown_seconds,
        )
    for label, value in (
        ("اینستاگرام", settings.instagram_cookies_file),
        ("یوتیوب", settings.youtube_cookies_file),
    ):
        if not value:
            logger.info("فایل کوکی %s: تنظیم نشده", label)
        elif settings.cookies_path_for("youtube" if label == "یوتیوب" else "instagram"):
            logger.info("فایل کوکی %s: ✅", label)
        else:
            logger.warning("فایل کوکی %s تنظیم شده ولی پیدا نشد: %s", label, value)


async def post_shutdown(application: Application) -> None:
    db: Database = application.bot_data.get("db")  # type: ignore[assignment]
    if db is not None:
        db.close()
    logger.info("ربات خاموش شد.")


def build_application() -> Application:
    db = Database(settings.db_path)
    ctx = AppContext(settings, db)

    application = (
        ApplicationBuilder()
        .token(settings.bot_token)
        .concurrent_updates(True)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.bot_data["db"] = db
    application.bot_data["ctx"] = ctx
    application.bot_data["settings"] = settings

    # --- دستورها -------------------------------------------------------
    application.add_handler(CommandHandler("start", commands.start))
    application.add_handler(CommandHandler("help", commands.help_command))
    application.add_handler(CommandHandler("stats", commands.my_stats))
    application.add_handler(CommandHandler("cancel", commands.cancel))
    application.add_handler(CommandHandler("id", commands.show_id))
    application.add_handler(CommandHandler("groups", media.group_status))

    # --- ادمین ---------------------------------------------------------
    application.add_handler(CommandHandler("admin", admin.admin_panel))
    application.add_handler(CommandHandler("astats", admin.stats))
    application.add_handler(CommandHandler("broadcast", admin.broadcast))
    application.add_handler(CommandHandler("block", admin.block_user))
    application.add_handler(CommandHandler("unblock", admin.unblock_user))
    application.add_handler(CommandHandler("cleanup", admin.cleanup))
    application.add_handler(CommandHandler("pending", admin.pending_count))

    # --- دکمه‌های شیشه‌ای ------------------------------------------------
    application.add_handler(
        CallbackQueryHandler(media.on_quality_selected, pattern=r"^(dl|cancel):")
    )
    application.add_handler(
        CallbackQueryHandler(media.on_group_quality, pattern=r"^(gq|gc):")
    )
    application.add_handler(
        CallbackQueryHandler(media.on_stop_pressed, pattern=r"^stop:")
    )
    application.add_handler(
        CallbackQueryHandler(admin.admin_callback, pattern=r"^admin:")
    )

    # --- متن‌ها ---------------------------------------------------------
    application.add_handler(
        MessageHandler(filters.Text([BTN_HELP]), commands.help_command)
    )
    application.add_handler(
        MessageHandler(filters.Text([BTN_STATS]), commands.my_stats)
    )
    application.add_handler(
        MessageHandler(filters.Text([BTN_SUPPORT]), commands.support)
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, media.handle_message)
    )

    application.add_error_handler(commands.error_handler)
    return application


def main() -> int:
    setup_logging()

    errors = validate()
    if errors:
        for error in errors:
            logger.error("پیکربندی ناقص: %s", error)

        example = settings.base_dir / ".env.example"
        env_file = settings.base_dir / ".env"
        if not env_file.exists() and example.exists():
            try:
                env_file.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
                logger.info("فایل .env ساخته شد: %s", env_file)
            except OSError as exc:
                logger.debug("ساخت .env ناموفق بود: %s", exc)
            logger.error("فایل .env را باز کنید و BOT_TOKEN و ADMIN_IDS را وارد کنید.")
        else:
            logger.error(
                "مقادیر را در .env یا متغیرهای محیطی ربات کامل کنید "
                "(BOT_TOKEN و ADMIN_IDS)."
            )
        logger.error("برای بررسی کامل:  python check_setup.py")
        return 1

    logger.info("راه‌اندازی ربات...")
    logger.info("پوشه داده: %s", settings.data_root)
    logger.info("سقف حجم فایل: %s مگابایت", settings.max_upload_mb)
    logger.info("سقف حجم دانلود: %s مگابایت", settings.max_filesize_bytes // (1024 * 1024))
    logger.info("محدودیت روزانه هر کاربر: %s", settings.daily_limit_per_user or "بی‌نهایت")

    application = build_application()

    logger.info("ربات در حال اجراست. برای توقف Ctrl+C را بزنید.")
    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
        close_loop=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
