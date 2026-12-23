"""هندلرهای عمومی ربات."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from ..keyboards import BTN_HELP, BTN_STATS, BTN_SUPPORT, main_keyboard
from ..services.filesender import sender

logger = logging.getLogger(__name__)

WELCOME = (
    "سلام {name} 👋\n\n"
    "من می‌توانم محتوا را از اینستاگرام و یوتیوب دانلود کنم و برایتان بفرستم.\n\n"
    "<b>چطور استفاده کنم؟</b>\n"
    "فقط لینک را برایم بفرستید:\n"
    "• <code>https://www.youtube.com/watch?v=...</code>\n"
    "• <code>https://www.instagram.com/p/...</code>\n"
    "• <code>https://www.instagram.com/reel/...</code>\n\n"
    "برای یوتیوب می‌توانید کیفیت را انتخاب کنید (تا 1080p)، یا فقط صدای MP3 بگیرید."
)

HELP_TEXT = (
    "<b>📖 راهنما</b>\n\n"
    "<b>🔹 در چت خصوصی</b>\n"
    "لینک را بفرستید، کیفیت را انتخاب کنید و فایل را بگیرید.\n\n"
    "<b>🔹 در گروه</b>\n"
    "فقط لینک را در گروه پیست کنید — ربات خودکار دانلود می‌کند و\n"
    "ویدئو را <b>به‌عنوان ریپلای روی همان پیام شما</b> می‌فرستد.\n"
    "زیر ویدئو دکمه‌هایی هست تا کیفیت دیگری (مثلاً فقط صدا) بگیرید.\n\n"
    "<b>دستورها</b>\n"
    "/start — شروع\n"
    "/help — همین راهنما\n"
    "/stats — آمار شخصی و سهمیه امروز\n"
    "/groups — وضعیت کار ربات در گروه‌ها\n"
    "/cancel — لغو عملیات جاری\n"
    "/id — نمایش آیدی عددی شما\n\n"
    "<b>نکته‌ها</b>\n"
    f"• سقف حجم هر فایل در تلگرام: حدود {sender.max_bytes // (1024 * 1024)} مگابایت.\n"
    "• محتوای خصوصی اینستاگرام بدون کوکی قابل دانلود نیست.\n"
    "• اگر ربات در گروه لینک‌ها را نمی‌بیند، حالت حریم خصوصی را در\n"
    "  @BotFather خاموش کنید (/groups توضیح می‌دهد).\n"
    "• دانلود محتوای دارای حق نشر را فقط برای استفاده شخصی انجام دهید."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        return
    app = context.application
    app.bot_data["db"].upsert_user(user.id, user.username, user.first_name)

    name = user.first_name or "دوست عزیز"
    await update.effective_message.reply_text(
        WELCOME.format(name=name),
        parse_mode=ParseMode.HTML,
        reply_markup=main_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        HELP_TEXT, parse_mode=ParseMode.HTML, reply_markup=main_keyboard()
    )


async def my_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        return
    app = context.application
    db = app.bot_data["db"]
    settings = app.bot_data["settings"]

    db.upsert_user(user.id, user.username, user.first_name)
    used = db.get_today_usage(user.id)
    limit = settings.daily_limit_per_user
    quota = "بدون محدودیت ∞" if limit <= 0 else f"{used} از {limit}"

    text = (
        "<b>📊 آمار شما</b>\n\n"
        f"🆔 آیدی: <code>{user.id}</code>\n"
        f"📥 دانلود امروز: {quota}\n"
    )
    if settings.is_admin(user.id):
        text += "\n👑 شما ادمین هستید. /admin را بزنید."
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def show_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if user is None or chat is None:
        return
    await update.effective_message.reply_text(
        f"🆔 آیدی شما: <code>{user.id}</code>\n💬 آیدی این چت: <code>{chat.id}</code>",
        parse_mode=ParseMode.HTML,
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("current_job", None)
    await update.effective_message.reply_text("✅ عملیات جاری لغو شد.")


async def support(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings = context.application.bot_data["settings"]
    admins = "، ".join(f"<code>{i}</code>" for i in settings.admin_ids) or "تعیین نشده"
    await update.effective_message.reply_text(
        f"<b>💬 پشتیبانی</b>\n\nبرای گزارش مشکل با ادمین‌ها تماس بگیرید:\n{admins}",
        parse_mode=ParseMode.HTML,
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("خطای پردازش آپدیت: %s", context.error, exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ خطای غیرمنتظره‌ای رخ داد. لطفاً دوباره تلاش کنید."
            )
        except Exception:  # noqa: BLE001
            logger.debug("ارسال پیام خطا ناموفق بود.")
