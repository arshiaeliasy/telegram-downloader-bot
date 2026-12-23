"""کیبوردهای شیشه‌ای (inline) و دکمه‌های Reply."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup

from .services.downloader import QUALITY_PRESETS

# ---------------------------------------------------------------------------
# دکمه‌های اصلی
# ---------------------------------------------------------------------------

BTN_HELP = "📖 راهنما"
BTN_STATS = "📊 آمار من"
BTN_SUPPORT = "💬 پشتیبانی"


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[BTN_HELP, BTN_STATS], [BTN_SUPPORT]],
        resize_keyboard=True,
        input_field_placeholder="لینک یوتیوب یا اینستاگرام را بفرستید...",
    )


# ---------------------------------------------------------------------------
# انتخاب کیفیت در چت خصوصی
# ---------------------------------------------------------------------------


def quality_keyboard(token: str, keys: list[str]) -> InlineKeyboardMarkup:
    """دکمه انتخاب کیفیت؛ هر ردیف حداکثر دو دکمه."""
    buttons = [
        InlineKeyboardButton(QUALITY_PRESETS[k].label, callback_data=f"dl:{token}:{k}")
        for k in keys
        if k in QUALITY_PRESETS
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton("❌ انصراف", callback_data=f"cancel:{token}")])
    return InlineKeyboardMarkup(rows)


def cancel_keyboard(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⏹ توقف دانلود", callback_data=f"stop:{token}")]]
    )


# ---------------------------------------------------------------------------
# تغییر کیفیت پس از ارسال در گروه
# ---------------------------------------------------------------------------


def group_quality_keyboard(token: str, keys: list[str], current: str) -> InlineKeyboardMarkup:
    """دکمه‌های کیفیت جایگزین؛ گزینه فعلی نمایش داده نمی‌شود."""
    buttons = [
        InlineKeyboardButton(QUALITY_PRESETS[k].label, callback_data=f"gq:{token}:{k}")
        for k in keys
        if k in QUALITY_PRESETS and k != current
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton("❌ بستن", callback_data=f"gc:{token}")])
    return InlineKeyboardMarkup(rows)


def group_hint_text(current_label: str) -> str:
    return f"کیفیت فعلی: <b>{current_label}</b>\nبرای دریافت کیفیت دیگر انتخاب کنید:"


# ---------------------------------------------------------------------------
# ادمین
# ---------------------------------------------------------------------------


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📊 آمار کلی", callback_data="admin:stats"),
                InlineKeyboardButton("🧹 پاک‌سازی فایل‌ها", callback_data="admin:cleanup"),
            ],
        ]
    )
