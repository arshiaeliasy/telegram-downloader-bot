"""هندلر اصلی: دریافت لینک، دانلود و ارسال در چت خصوصی و گروه.

رفتار در گروه:
  • هر عضو فقط لینک را پیست می‌کند؛ ربات خودکار دانلود می‌کند.
  • ویدئو به‌عنوان ریپلای روی همان پیام لینک می‌آید.
  • یک پیام وضعیت کوتاه نشان داده و پس از پایان حذف می‌شود.
  • زیر ویدئو دکمه تغییر کیفیت هست تا کاربر کیفیت دیگری بگیرد.

رفتار در چت خصوصی:
  • نمایش دکمه‌های انتخاب کیفیت و نوار پیشرفت زنده.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from telegram import Chat, Update
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from ..context import PendingJob
from ..keyboards import (
    group_hint_text,
    group_quality_keyboard,
    main_keyboard,
    quality_keyboard,
)
from ..services.downloader import (
    DOWNLOAD_FALLBACK_CHAIN,
    TOO_LARGE_MESSAGE,
    DownloadError,
    QUALITY_PRESETS,
    downloader,
)
from ..services.filesender import sender
from ..services.groups import RecentJob, group_settings, make_token
from ..utils import (
    detect_platform,
    human_size,
    normalize_url,
    safe_rmtree,
)

logger = logging.getLogger(__name__)

PROGRESS_EDIT_INTERVAL = 2.5
DOWNLOAD_TIMEOUT = 900

GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}


class TargetMessage:
    """آداپتور سبک: مثل Message رفتار می‌کند ولی فقط برای ریپلای کردن.

    وقتی کاربر دکمه «تغییر کیفیت» را می‌زند، پیام اصلی لینک در دسترس است.
    این کلاس دقیقاً همان رابطی را می‌دهد که منطق دانلود لازم دارد
    (`reply_text`, `reply_video`, `reply_audio`, `reply_document`, ...).
    """

    # متد ریپلای → (متد Bot API، نام پارامتر اول)
    _PASSTHROUGH: dict[str, tuple[str, str]] = {
        "reply_text": ("send_message", "text"),
        "reply_video": ("send_video", "video"),
        "reply_audio": ("send_audio", "audio"),
        "reply_document": ("send_document", "document"),
        "reply_photo": ("send_photo", "photo"),
        "reply_animation": ("send_animation", "animation"),
        "reply_media_group": ("send_media_group", "media"),
    }

    def __init__(self, chat_id: int, message_id: int, bot) -> None:
        self.chat_id = chat_id
        self.message_id = message_id
        self._bot = bot

    @property
    def chat(self):
        return None

    @property
    def reply_to_message(self) -> "TargetMessage":
        return self

    def __getattr__(self, name: str):
        entry = self._PASSTHROUGH.get(name)
        if entry is None:
            raise AttributeError(name)
        bot_method, first_param = entry

        async def call(*args, **kwargs):
            if args:
                # پارامتر اول باید با نام درست پاس شود
                kwargs[first_param] = args[0]
                if len(args) > 1:
                    logger.debug("آرگومان‌های اضافی نادیده گرفته شد: %s", args[1:])
            kwargs.setdefault("chat_id", self.chat_id)
            kwargs.setdefault("reply_to_message_id", self.message_id)
            return await getattr(self._bot, bot_method)(**kwargs)

        return call


@dataclass
class Outcome:
    """نتیجه یک تلاش دانلود."""

    result: object | None = None        # DownloadResult یا None
    quality_key: str = "best"           # کیفیتی که واقعاً استفاده شد
    job_dir: Path | None = None         # پوشه موقت، برای پاک‌سازی توسط فراخوان
    reason: str = ""                    # "timeout" | "toolarge" | "error" | ""

    @property
    def ok(self) -> bool:
        return bool(self.result is not None and getattr(self.result, "ok", False))

    @property
    def error(self) -> str:
        if self.result is not None:
            message = getattr(self.result, "error", "") or ""
            if message:
                return message
        if self.reason == "timeout":
            return "دانلود بیش از حد طول کشید و لغو شد."
        if self.reason == "toolarge":
            return (
                "فایل حتی با پایین‌ترین کیفیت هم از سقف حجم مجاز بزرگ‌تر است.\n"
                "برای ویدئوی بلندتر از «فقط صدا (MP3)» استفاده کنید."
            )
        return "خطای نامشخص در دانلود."

    def cleanup(self) -> None:
        if self.job_dir is not None:
            safe_rmtree(self.job_dir)
            self.job_dir = None


# ---------------------------------------------------------------------------
# کمکی‌های نمایش
# ---------------------------------------------------------------------------


def _is_group(chat: Chat | None) -> bool:
    return bool(chat and chat.type in GROUP_TYPES)


def _progress_bar(percent: float, width: int = 12) -> str:
    filled = max(0, min(width, int(percent / 100 * width)))
    return "█" * filled + "░" * (width - filled)


def _progress_text(status: dict) -> str:
    downloaded = int(status.get("downloaded_bytes") or 0)
    total = int(status.get("total_bytes") or status.get("total_bytes_estimate") or 0)
    speed = status.get("speed") or 0

    if total > 0:
        percent = downloaded / total * 100
        bar = f"{_progress_bar(percent)} {percent:.1f}%"
        size_line = f"{human_size(downloaded)} از {human_size(total)}"
    else:
        bar = f"{_progress_bar(0)} ؟"
        size_line = human_size(downloaded)

    lines = ["⬇️ <b>در حال دانلود...</b>", bar, size_line]
    if speed:
        lines.append(f"🚀 سرعت: {human_size(speed)}/ثانیه")
    return "\n".join(lines)


async def _safe_edit(message, text: str, reply_markup=None) -> bool:
    try:
        await message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
        return True
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            logger.debug("ویرایش پیام ناموفق: %s", exc)
    except TelegramError as exc:
        logger.debug("ویرایش پیام ناموفق: %s", exc)
    return False


async def _safe_delete(message) -> None:
    if message is None:
        return
    try:
        await message.delete()
    except TelegramError as exc:
        logger.debug("حذف پیام ناموفق: %s", exc)


async def _flash(message, text: str, keep: bool = False) -> None:
    """پیام کوتاه خطا/اطلاع؛ در گروه بعد از چند ثانیه حذف می‌شود."""
    try:
        sent = await message.reply_text(text)
    except TelegramError as exc:
        logger.debug("ارسال پیام ناموفق: %s", exc)
        return
    if keep:
        return
    await asyncio.sleep(6)
    await _safe_delete(sent)


def _alternatives(current: str, available: list[str] | None = None) -> list[str]:
    """کیفیت‌های جایگزین برای دکمه‌ها: فقط ضعیف‌ترها + صدا.

    کیفیتی که همین حالا فرستاده شده و کیفیت‌های بالاتر نمایش داده نمی‌شوند.
    """
    chain = DOWNLOAD_FALLBACK_CHAIN
    if current in chain:
        weaker = chain[chain.index(current) + 1 :]
    else:
        weaker = list(chain)

    result = [k for k in weaker if k in QUALITY_PRESETS]
    if available:
        result.extend(
            k for k in available if k in QUALITY_PRESETS and k in weaker and k not in result
        )
    return result


def _build_caption(info, quality_key: str) -> str:
    label = QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["best"]).label
    return f"{info.caption}\n\n🎚 {label}"


# ---------------------------------------------------------------------------
# موتور دانلود با بازگشت خودکار به کیفیت پایین‌تر
# ---------------------------------------------------------------------------


async def _download_with_fallback(
    *,
    settings,
    url: str,
    quality_key: str,
    available: list[str],
    status_message=None,
    show_progress: bool = True,
) -> Outcome:
    """دانلود می‌کند؛ اگر فایل از سقف تلگرام بزرگ‌تر بود کیفیت را پایین می‌آورد."""
    chain: list[str] = [quality_key]
    for key in DOWNLOAD_FALLBACK_CHAIN:
        if key != quality_key and (not available or key in available):
            chain.append(key)
    # صدا معمولاً آخرین گزینه است
    if "audio" in chain:
        chain.remove("audio")
        chain.append("audio")

    last: Outcome | None = None

    for index, key in enumerate(chain):
        job_dir = settings.downloads_dir / f"job_{secrets.token_hex(8)}"
        outcome = Outcome(quality_key=key, job_dir=job_dir)

        if status_message is not None and show_progress:
            await _safe_edit(
                status_message,
                f"⬇️ <b>در حال دانلود...</b>\n🎚 {QUALITY_PRESETS[key].label}",
            )

        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=4)
        loop = asyncio.get_running_loop()

        def on_progress(status: dict) -> None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, status)
            except Exception:  # noqa: BLE001 - صف پر است
                pass

        async def consume() -> None:
            last_edit = 0.0
            while True:
                status = await queue.get()
                now = time.monotonic()
                if (
                    show_progress
                    and status_message is not None
                    and now - last_edit >= PROGRESS_EDIT_INTERVAL
                ):
                    last_edit = now
                    await _safe_edit(status_message, _progress_text(status))

        progress_task = asyncio.create_task(consume()) if show_progress else None
        try:
            result = await asyncio.wait_for(
                downloader.download(url, key, job_dir, progress_cb=on_progress),
                timeout=DOWNLOAD_TIMEOUT,
            )
            outcome.result = result
        except asyncio.TimeoutError:
            outcome.reason = "timeout"
        except Exception:  # noqa: BLE001
            logger.exception("خطای غیرمنتظره در دانلود")
            outcome.reason = "error"
        finally:
            if progress_task is not None:
                progress_task.cancel()
                try:
                    await progress_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass

        # تشخیص «بزرگ‌تر از سقف» تا کیفیت پایین‌تر امتحان شود
        if not outcome.ok:
            message = getattr(outcome.result, "error", "") or ""
            if message == TOO_LARGE_MESSAGE:
                outcome.reason = "toolarge"
            outcome.cleanup()
            last = outcome
            continue

        too_big = outcome.result.size > settings.max_upload_bytes
        if too_big and index < len(chain) - 1:
            logger.info(
                "فایل %s از سقف تلگرام گذشت؛ تلاش با کیفیت پایین‌تر",
                human_size(outcome.result.size),
            )
            outcome.reason = "toolarge"
            outcome.cleanup()
            last = outcome
            continue

        return outcome

    return last or Outcome(quality_key=quality_key)


# ---------------------------------------------------------------------------
# مرحله ۱: دریافت پیام
# ---------------------------------------------------------------------------


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if message is None or user is None or chat is None or not message.text:
        return

    # پیام ربات‌های دیگر را نادیده بگیر (جلوگیری از حلقه و دانلود ناخواسته)
    if getattr(user, "is_bot", False):
        return

    is_group = _is_group(chat)
    url = normalize_url(message.text)

    if not url:
        if not is_group:
            await message.reply_text(
                "🤔 لینکی در پیام شما پیدا نشد.\n"
                "یک لینک یوتیوب یا اینستاگرام بفرستید.",
                reply_markup=main_keyboard(),
            )
        return

    platform = detect_platform(url)
    if platform is None:
        if not is_group:
            await message.reply_text(
                "❌ فقط لینک <b>یوتیوب</b> و <b>اینستاگرام</b> پشتیبانی می‌شود.",
                parse_mode=ParseMode.HTML,
            )
        return

    app = context.application
    db = app.bot_data["db"]
    settings = app.bot_data["settings"]

    db.upsert_user(user.id, user.username, user.first_name)
    if db.is_blocked(user.id):
        if not is_group:
            await message.reply_text("⛔️ دسترسی شما توسط ادمین مسدود شده است.")
        return

    if is_group:
        await _handle_group(
            context=context,
            chat_id=chat.id,
            user_id=user.id,
            user_name=user.first_name or "",
            target=message,
            url=url,
        )
    else:
        await _handle_private(update, context, url, platform)


# ---------------------------------------------------------------------------
# مسیر گروه
# ---------------------------------------------------------------------------


async def _handle_group(
    *,
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    user_id: int,
    user_name: str,
    target,
    url: str,
) -> None:
    settings = context.application.bot_data["settings"]
    db = context.application.bot_data["db"]

    if not settings.group_auto_download:
        return
    if group_settings.is_active(chat_id, url):
        return
    if group_settings.concurrent(chat_id) >= max(1, settings.group_max_concurrent):
        logger.debug("گروه %s به سقف دانلود همزمان رسید", chat_id)
        return

    if not settings.is_admin(user_id):
        remaining = group_settings.cooldown_remaining(
            chat_id, user_id, settings.group_cooldown_seconds
        )
        if remaining > 0:
            await _flash(target, f"⏳ {remaining} ثانیه دیگر می‌توانید لینک بفرستید.")
            return

        quota = db.remaining_quota(user_id, settings.daily_limit_per_user)
        if quota == 0:
            await _flash(target, "🚫 سهمیه امروز شما تمام شده است.")
            return

    quality_key = settings.group_auto_quality
    if quality_key not in QUALITY_PRESETS:
        quality_key = "best"

    platform = detect_platform(url) or "unknown"
    await _group_download(
        context=context,
        chat_id=chat_id,
        user_id=user_id,
        user_name=user_name,
        target=target,
        url=url,
        platform=platform,
        quality_key=quality_key,
    )


async def _group_download(
    *,
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    user_id: int,
    user_name: str,
    target,
    url: str,
    platform: str,
    quality_key: str,
    token: str | None = None,
) -> None:
    settings = context.application.bot_data["settings"]
    db = context.application.bot_data["db"]
    groups = group_settings

    token = token or make_token(url, chat_id, user_id)
    logger.info(
        "دانلود گروه %s از %s (%s) با کیفیت %s",
        chat_id,
        user_name or user_id,
        platform,
        quality_key,
    )
    groups.begin_active(chat_id, url)
    groups.enter(chat_id)
    status = None
    outcome = None

    try:
        try:
            status = await target.reply_text("🔍 در حال بررسی لینک...")
            info = await downloader.extract_info(url)
        except DownloadError as exc:
            await _safe_delete(status)
            await _flash(target, f"❌ {exc}")
            return
        except asyncio.TimeoutError:
            await _safe_delete(status)
            await _flash(target, "⏰ بررسی لینک طول کشید. دوباره تلاش کنید.")
            return
        except Exception:  # noqa: BLE001
            logger.exception("خطای استخراج اطلاعات در گروه")
            await _safe_delete(status)
            await _flash(target, "❌ خطای غیرمنتظره در بررسی لینک.")
            return

        available = downloader.available_quality_keys(info)
        if quality_key not in available and available:
            quality_key = available[0]

        outcome = await _download_with_fallback(
            settings=settings,
            url=url,
            quality_key=quality_key,
            available=available,
            status_message=status,
            show_progress=False,
        )

        await _safe_delete(status)
        status = None

        if not outcome.ok:
            await _flash(target, f"❌ {outcome.error}")
            db.log_download(
                user_id, platform, url, info.title, outcome.quality_key,
                status="error", error=outcome.error,
            )
            return

        result = outcome.result
        total_size = result.size
        sent, warnings = await sender.send_files(
            target,
            result.files,
            _build_caption(info, outcome.quality_key),
            quote=True,
            silent=settings.group_silent,
        )

        if not sent:
            detail = "\n".join(f"• {w}" for w in warnings) or "دلیل نامشخص"
            await _flash(target, f"⚠️ ارسال نشد:\n{detail}")
            db.log_download(
                user_id, platform, url, result.title, outcome.quality_key,
                total_size, status="error", error="; ".join(warnings),
            )
            return

        db.log_download(
            user_id, platform, url, result.title, outcome.quality_key,
            total_size, status="ok",
        )
        db.increment_usage(user_id)
        groups.mark_download(chat_id, user_id)

        # دکمه‌های تغییر کیفیت
        alternatives = _alternatives(outcome.quality_key, available)
        if alternatives:
            try:
                hint = await target.reply_text(
                    group_hint_text(QUALITY_PRESETS[outcome.quality_key].label),
                    parse_mode=ParseMode.HTML,
                    reply_markup=group_quality_keyboard(
                        token, alternatives, outcome.quality_key
                    ),
                )
                groups.remember(
                    RecentJob(
                        token=token,
                        chat_id=chat_id,
                        user_id=user_id,
                        url=url,
                        quality_key=outcome.quality_key,
                        created_at=time.monotonic(),
                        message_id=hint.message_id,
                    )
                )
            except TelegramError as exc:
                logger.debug("ارسال دکمه‌های کیفیت ناموفق: %s", exc)
    finally:
        if outcome is not None:
            outcome.cleanup()
        if status is not None:
            await _safe_delete(status)
        groups.leave(chat_id)
        groups.end_active(chat_id, url)


# ---------------------------------------------------------------------------
# مسیر چت خصوصی
# ---------------------------------------------------------------------------


async def _handle_private(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
    platform: str,
) -> None:
    message = update.effective_message
    user = update.effective_user
    settings = context.application.bot_data["settings"]
    db = context.application.bot_data["db"]

    if not settings.is_admin(user.id):
        quota = db.remaining_quota(user.id, settings.daily_limit_per_user)
        if quota == 0:
            await message.reply_text(
                f"🚫 سهمیه امروز شما ({settings.daily_limit_per_user} دانلود) تمام شده است.\n"
                "فردا دوباره تلاش کنید."
            )
            return

    status = await message.reply_text("🔍 در حال بررسی لینک...")

    try:
        info = await downloader.extract_info(url)
    except DownloadError as exc:
        await _safe_edit(status, f"❌ {exc}")
        return
    except asyncio.TimeoutError:
        await _safe_edit(status, "⏰ بررسی لینک طول کشید. دوباره تلاش کنید.")
        return
    except Exception:  # noqa: BLE001
        logger.exception("خطای استخراج اطلاعات")
        await _safe_edit(status, "❌ خطای غیرمنتظره در بررسی لینک.")
        return

    keys = downloader.available_quality_keys(info)

    if len(keys) == 1 and keys[0] == "best":
        await _safe_edit(status, f"📥 {info.caption}\n\nدانلود آغاز شد...")
        await _private_download(
            context, user.id, url, platform, "best", status, info
        )
        return

    token = secrets.token_hex(8)
    context.application.bot_data["ctx"].add_pending(
        PendingJob(
            token=token,
            user_id=user.id,
            chat_id=message.chat_id,
            url=url,
            info=info,
            quality_keys=keys,
        )
    )

    text = f"🎯 {info.caption}\n\n<b>کیفیت مورد نظر را انتخاب کنید:</b>"
    keyboard = quality_keyboard(token, keys)
    try:
        await status.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    except TelegramError:
        await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)


async def _private_download(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    url: str,
    platform: str,
    quality_key: str,
    status_message,
    info,
) -> None:
    settings = context.application.bot_data["settings"]
    db = context.application.bot_data["db"]

    outcome = await _download_with_fallback(
        settings=settings,
        url=url,
        quality_key=quality_key,
        available=downloader.available_quality_keys(info),
        status_message=status_message,
        show_progress=True,
    )

    try:
        if not outcome.ok:
            await _safe_edit(status_message, f"❌ {outcome.error}")
            db.log_download(
                user_id, platform, url, info.title, outcome.quality_key,
                status="error", error=outcome.error,
            )
            return

        result = outcome.result
        total_size = result.size
        await _safe_edit(
            status_message, f"📤 <b>در حال ارسال...</b>\n{human_size(total_size)}"
        )

        sent, warnings = await sender.send_files(
            status_message, result.files, _build_caption(info, outcome.quality_key)
        )

        if sent:
            db.log_download(
                user_id, platform, url, result.title, outcome.quality_key,
                total_size, status="ok",
            )
            db.increment_usage(user_id)
            await _safe_edit(status_message, "✅ دانلود و ارسال انجام شد.")
        else:
            detail = "\n".join(f"• {w}" for w in warnings) or "دلیل نامشخص"
            await _safe_edit(status_message, f"❌ ارسال فایل ناموفق بود:\n{detail}")

        if warnings:
            try:
                await status_message.reply_text(
                    "⚠️ نکات:\n" + "\n".join(f"• {w}" for w in warnings)
                )
            except TelegramError:
                pass
    finally:
        outcome.cleanup()


# ---------------------------------------------------------------------------
# مرحله ۲: انتخاب کیفیت در چت خصوصی
# ---------------------------------------------------------------------------


async def on_quality_selected(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    message = query.message
    user = query.from_user
    if message is None:
        await query.answer()
        return

    parts = (query.data or "").split(":")

    if parts[0] == "cancel" and len(parts) == 2:
        context.application.bot_data["ctx"].pop_pending(parts[1])
        await query.answer("لغو شد.")
        await _safe_edit(message, "❌ عملیات لغو شد.")
        return

    if parts[0] != "dl" or len(parts) != 3:
        await query.answer("دستور نامعتبر.")
        return

    token, quality_key = parts[1], parts[2]
    job = context.application.bot_data["ctx"].pop_pending(token)

    if job is None or job.user_id != user.id:
        await query.answer("منقضی شده است. لینک را دوباره بفرستید.", show_alert=True)
        await _safe_edit(message, "⌛️ منقضی شد. لطفاً لینک را دوباره بفرستید.")
        return

    label = QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["best"]).label
    await query.answer(f"{label} انتخاب شد")
    await _safe_edit(
        message, f"📥 {job.info.caption}\n\nدانلود با کیفیت {label} آغاز شد..."
    )
    await _private_download(
        context, user.id, job.url, job.info.platform, quality_key, message, job.info
    )


# ---------------------------------------------------------------------------
# مرحله ۳: تغییر کیفیت در گروه
# ---------------------------------------------------------------------------


async def on_group_quality(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = query.from_user
    parts = (query.data or "").split(":")

    if parts[0] == "gc" and len(parts) == 2:
        group_settings.forget(parts[1])
        await query.answer()
        if query.message:
            await _safe_delete(query.message)
        return

    if parts[0] != "gq" or len(parts) != 3:
        await query.answer("دستور نامعتبر.")
        return

    token, quality_key = parts[1], parts[2]
    job = group_settings.get_recent(token)

    if job is None:
        await query.answer("این گزینه منقضی شده است. لینک را دوباره بفرستید.", show_alert=True)
        return

    settings = context.application.bot_data["settings"]
    if not settings.is_admin(user.id):
        remaining = group_settings.cooldown_remaining(
            job.chat_id, user.id, settings.group_cooldown_seconds
        )
        if remaining > 0:
            await query.answer(f"⏳ {remaining} ثانیه صبر کنید.", show_alert=True)
            return

    label = QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["best"]).label
    await query.answer(f"دانلود با {label}...")

    # پیام اصلی لینک را قبل از حذف پیام دکمه‌ها بگیر
    original = query.message.reply_to_message if query.message else None
    if query.message:
        await _safe_delete(query.message)
    group_settings.forget(token)

    if original is None:
        await query.answer("پیام اصلی پیدا نشد؛ لینک را دوباره بفرستید.", show_alert=True)
        return

    target = TargetMessage(
        chat_id=job.chat_id,
        message_id=original.message_id,
        bot=context.bot,
    )

    try:
        await _group_download(
            context=context,
            chat_id=job.chat_id,
            user_id=user.id,
            user_name=user.first_name or "",
            target=target,
            url=job.url,
            platform=detect_platform(job.url) or "unknown",
            quality_key=quality_key,
            token=make_token(job.url, job.chat_id, user.id),
        )
    except TelegramError as exc:
        logger.warning("دانلود مجدد در گروه ناموفق: %s", exc)


# ---------------------------------------------------------------------------
# تنظیمات حریم خصوصی گروه
# ---------------------------------------------------------------------------

PRIVACY_HINT = (
    "گروه‌ها فعال هستند، ولی توجه کنید:\n\n"
    "اگر ربات در گروه فقط به دستورها پاسخ می‌دهد و لینک‌ها را نمی‌بیند، "
    "باید حالت حریم خصوصی را خاموش کنید:\n"
    "1️⃣ در تلگرام به @BotFather پیام بدهید\n"
    "2️⃣ دستور /mybots → ربات خود → Bot Settings → "
    "Group Privacy → Turn off\n"
    "3️⃣ در گروه، ربات را حذف و دوباره اضافه کنید (یا ادمینش کنید)"
)


async def group_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """بررسی اینکه ربات می‌تواند پیام‌های گروه را ببیند یا نه."""
    message = update.effective_message
    chat = update.effective_chat
    settings = context.application.bot_data["settings"]

    lines = ["<b>⚙️ وضعیت گروه</b>", ""]

    lines.append(
        f"دانلود خودکار در گروه: {'✅ روشن' if settings.group_auto_download else '❌ خاموش'}"
    )
    lines.append(f"کیفیت خودکار: <code>{settings.group_auto_quality}</code>")
    cooldown = settings.group_cooldown_seconds
    lines.append(
        f"ضد اسپم: {'بدون محدودیت' if cooldown <= 0 else f'{cooldown} ثانیه برای هر نفر'}"
    )
    lines.append(f"حداکثر دانلود همزمان: {settings.group_max_concurrent}")

    try:
        me = await context.bot.get_me()
        raw = getattr(me, "can_read_all_group_messages", None)
        if raw is None:
            # در نسخه‌های قدیمی‌تر ممکن است در دسترس نباشد
            lines.append("\nوضعیت حریم خصوصی: نامشخص")
        elif raw:
            lines.append("\n✅ ربات همه پیام‌های گروه را می‌بیند.")
        else:
            lines.append("\n⚠️ ربات فقط دستورها را می‌بیند، نه لینک‌های عادی.")
    except TelegramError as exc:
        logger.debug("get_me ناموفق: %s", exc)

    lines.append("")
    lines.append(PRIVACY_HINT)

    if chat and _is_group(chat):
        lines.append("")
        lines.append(f"🆔 آیدی این گروه: <code>{chat.id}</code>")

    await message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


# ---------------------------------------------------------------------------
# توقف دانلود
# ---------------------------------------------------------------------------


async def on_stop_pressed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    job = context.user_data.get("current_job")
    if job:
        job["cancel"]["cancelled"] = True
        await query.answer("در حال توقف...")
    else:
        await query.answer("دانلودی در جریان نیست.", show_alert=True)
