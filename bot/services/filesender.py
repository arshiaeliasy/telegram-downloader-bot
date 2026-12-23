"""ارسال فایل‌های دانلودشده به تلگرام با رعایت سقف حجم."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from telegram import InputMediaPhoto, Message
from telegram.error import TelegramError

from .. import ffmpeg_locator
from ..config import settings
from ..utils import human_size

logger = logging.getLogger(__name__)

VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}
AUDIO_EXTS = {".mp3", ".m4a", ".opus", ".ogg", ".aac", ".wav"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def has_ffmpeg() -> bool:
    """آیا ffmpeg قابل اجرا است؟ (tools پروژه، PATH یا بسته pip)"""
    return ffmpeg_locator.available()


def probe_video(path: Path) -> tuple[int | None, int | None, int | None]:
    """(عرض، ارتفاع، مدت) با ffprobe.

    اگر ffprobe نباشد یا خطا بدهد `(None, None, None)` برمی‌گردد تا تلگرام
    خودش مشخصات ویدئو را تشخیص دهد (عبور مقدار اشتباه باعث خرابی پیش‌نمایش می‌شود).
    """
    ffprobe = ffmpeg_locator.ffprobe_path()
    if not ffprobe:
        return None, None, None

    cmd = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30, check=True
        ).stdout.split()
        values = [int(float(v)) for v in out if v.replace(".", "", 1).isdigit()]
    except (FileNotFoundError, subprocess.SubprocessError, ValueError, OSError) as exc:
        logger.debug("ffprobe ناموفق برای %s: %s", path.name, exc)
        return None, None, None

    if len(values) < 2:
        return None, None, None

    width = values[0] or None
    height = values[1] or None
    duration = values[2] if len(values) > 2 else None
    return width, height, duration


def classify(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in IMAGE_EXTS:
        return "photo"
    return "document"


class MediaSender:
    """ارسال فایل‌ها با حد حجم Bot API."""

    def __init__(self) -> None:
        self.max_bytes = settings.max_upload_bytes
        self._ffmpeg_available: bool | None = None

    @property
    def ffmpeg_available(self) -> bool:
        if self._ffmpeg_available is None:
            self._ffmpeg_available = has_ffmpeg()
            if not self._ffmpeg_available:
                logger.warning(
                    "ffmpeg پیدا نشد؛ ادغام کیفیت‌های بالا و ساخت MP3 کار نمی‌کند. "
                    "نصب: apt install -y ffmpeg  یا  pip install imageio-ffmpeg"
                )
        return self._ffmpeg_available

    async def send_files(
        self,
        message: Message,
        files: list[Path],
        caption: str | None = None,
        *,
        quote: bool = True,
        silent: bool = False,
    ) -> tuple[int, list[str]]:
        """ارسال فایل‌ها.

        Args:
            message: پیامی که فایل‌ها به آن پاسخ داده می‌شوند.
            files: فایل‌های آماده ارسال.
            caption: متن زیر فایل اول.
            quote: اگر True باشد، فایل به‌عنوان ریپلای روی پیام می‌آید.
            silent: ارسال بدون نوتیفیکیشن.

        Returns:
            (تعداد ارسال‌شده، لیست هشدارها)
        """
        sent = 0
        warnings: list[str] = []

        photos = [f for f in files if classify(f) == "photo"]
        others = [f for f in files if classify(f) != "photo"]

        # عکس‌ها را به‌صورت آلبوم بفرست (حداکثر ۱۰ تا در هر آلبوم)
        for i in range(0, len(photos), 10):
            chunk = photos[i : i + 10]
            oversized = [f for f in chunk if f.stat().st_size > self.max_bytes]
            if oversized:
                warnings.extend(
                    f"{f.name} — {human_size(f.stat().st_size)} (بیش از سقف تلگرام)"
                    for f in oversized
                )
                chunk = [f for f in chunk if f.stat().st_size <= self.max_bytes]
            if not chunk:
                continue
            try:
                if len(chunk) == 1:
                    with chunk[0].open("rb") as fh:
                        await message.reply_photo(
                            fh,
                            caption=caption if sent == 0 else None,
                            quote=quote,
                            disable_notification=silent,
                        )
                else:
                    handles = list(self._opened(chunk))
                    media = [
                        InputMediaPhoto(
                            fh,
                            caption=caption if (sent == 0 and idx == 0) else None,
                        )
                        for idx, fh in enumerate(handles)
                    ]
                    try:
                        await message.reply_media_group(
                            media, quote=quote, disable_notification=silent
                        )
                    finally:
                        for fh in handles:
                            fh.close()
                sent += len(chunk)
            except TelegramError as exc:
                logger.warning("ارسال آلبوم ناموفق: %s", exc)
                warnings.append("ارسال گروهی عکس‌ها ناموفق بود.")

        for path in others:
            size = path.stat().st_size
            if size > self.max_bytes:
                warnings.append(f"{path.name} — {human_size(size)} (بیش از سقف تلگرام)")
                continue
            try:
                await self._send_one(
                    message,
                    path,
                    caption if sent == 0 else None,
                    quote=quote,
                    silent=silent,
                )
                sent += 1
            except TelegramError as exc:
                logger.warning("ارسال %s ناموفق: %s", path.name, exc)
                warnings.append(f"ارسال {path.name} ناموفق بود.")

        return sent, warnings

    @staticmethod
    def _opened(paths: list[Path]):
        for p in paths:
            yield p.open("rb")

    async def _send_one(
        self,
        message: Message,
        path: Path,
        caption: str | None,
        *,
        quote: bool = True,
        silent: bool = False,
    ) -> None:
        kind = classify(path)
        cap = (caption or "")[:1024] or None
        common = {
            "caption": cap,
            "quote": quote,
            "disable_notification": silent,
            "write_timeout": 240,
            "read_timeout": 240,
        }

        if kind == "video":
            width, height, duration = probe_video(path)
            extra: dict = {"supports_streaming": True}
            # فقط مقادیر واقعی را بفرست؛ مقدار حدسی پیش‌نمایش را خراب می‌کند
            if width and height:
                extra["width"] = width
                extra["height"] = height
            if duration:
                extra["duration"] = duration
            with path.open("rb") as fh:
                await message.reply_video(fh, **extra, **common)
        elif kind == "audio":
            with path.open("rb") as fh:
                await message.reply_audio(fh, title=path.stem, **common)
        else:
            with path.open("rb") as fh:
                await message.reply_document(fh, filename=path.name, **common)


sender = MediaSender()
