"""هندلرهای مخصوص ادمین."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from ..keyboards import admin_keyboard
from ..utils import clean_old_downloads, human_size

logger = logging.getLogger(__name__)


def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    settings = context.application.bot_data["settings"]
    return bool(user and settings.is_admin(user.id))


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update, context):
        await update.effective_message.reply_text("⛔️ این دستور فقط برای ادمین است.")
        return
    await update.effective_message.reply_text(
        "<b>👑 پنل ادمین</b>\n\n"
        "/stats — آمار کلی\n"
        "/broadcast متن — ارسال پیام همگانی\n"
        "/block آیدی — مسدود کردن کاربر\n"
        "/unblock آیدی — رفع مسدودیت\n"
        "/cleanup — پاک‌سازی فایل‌های موقت\n"
        "/pending — تعداد لینک‌های در انتظار انتخاب کیفیت",
        parse_mode=ParseMode.HTML,
        reply_markup=admin_keyboard(),
    )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update, context):
        await update.effective_message.reply_text("⛔️ این دستور فقط برای ادمین است.")
        return

    db = context.application.bot_data["db"]
    data = db.stats()
    platforms = "\n".join(
        f"  • {name}: {count}" for name, count in data["by_platform"].items()
    ) or "  • —"

    await update.effective_message.reply_text(
        "<b>📊 آمار کلی ربات</b>\n\n"
        f"👥 کاربران: {data['users']}\n"
        f"📥 کل دانلودها: {data['downloads_total']}\n"
        f"✅ موفق: {data['downloads_ok']}\n"
        f"❌ ناموفق: {data['downloads_failed']}\n"
        f"📅 امروز: {data['downloads_today']}\n\n"
        f"<b>به تفکیک پلتفرم</b>\n{platforms}",
        parse_mode=ParseMode.HTML,
    )


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update, context):
        return
    message = update.effective_message
    text = " ".join(context.args or []).strip()
    if not text:
        await message.reply_text("استفاده: <code>/broadcast متن پیام</code>", parse_mode=ParseMode.HTML)
        return

    db = context.application.bot_data["db"]
    user_ids = db.list_user_ids()
    status = await message.reply_text(f"📣 در حال ارسال به {len(user_ids)} کاربر...")

    ok = failed = 0
    for uid in user_ids:
        try:
            await context.bot.send_message(uid, text)
            ok += 1
        except TelegramError:
            failed += 1
        finally:
            # رعایت محدودیت نرخ تلگرام
            import asyncio

            await asyncio.sleep(0.05)

    await status.edit_text(f"✅ ارسال شد: {ok} | ❌ ناموفق: {failed}")


async def _toggle_block(update: Update, context: ContextTypes.DEFAULT_TYPE, blocked: bool) -> None:
    if not _is_admin(update, context):
        return
    message = update.effective_message
    args = context.args or []
    if not args or not args[0].lstrip("-").isdigit():
        await message.reply_text("استفاده: <code>/block 123456789</code>", parse_mode=ParseMode.HTML)
        return
    user_id = int(args[0])
    db = context.application.bot_data["db"]
    db.upsert_user(user_id, None, None)
    db.set_blocked(user_id, blocked)
    await message.reply_text(
        f"{'⛔️ مسدود شد' if blocked else '✅ رفع مسدودیت شد'}: <code>{user_id}</code>",
        parse_mode=ParseMode.HTML,
    )


async def block_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _toggle_block(update, context, True)


async def unblock_user(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _toggle_block(update, context, False)


async def cleanup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update, context):
        return
    settings = context.application.bot_data["settings"]
    removed = clean_old_downloads(settings.downloads_dir, max_age_hours=0)
    await update.effective_message.reply_text(f"🧹 {removed} مورد پاک‌سازی شد.")


async def pending_count(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update, context):
        return
    ctx = context.application.bot_data["ctx"]
    await update.effective_message.reply_text(
        f"⏳ لینک‌های در انتظار انتخاب کیفیت: {ctx.pending_count}"
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not _is_admin(update, context):
        await query.answer("⛔️ دسترسی ندارید.", show_alert=True)
        return

    action = (query.data or "").split(":", 1)[-1]
    if action == "stats":
        await query.answer()
        await stats(update, context)
    elif action == "cleanup":
        settings = context.application.bot_data["settings"]
        removed = clean_old_downloads(settings.downloads_dir, max_age_hours=0)
        await query.answer(f"{removed} مورد پاک شد.", show_alert=False)
    else:
        await query.answer("نامشخص.")
