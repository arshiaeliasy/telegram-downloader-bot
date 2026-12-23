"""ابزارهای عمومی: تشخیص لینک، فرمت حجم، پاک‌سازی فایل‌های موقت."""

from __future__ import annotations

import logging
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# تشخیص پلتفرم
# ---------------------------------------------------------------------------

INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am"}
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

# الگوی کلی لینک داخل متن
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def normalize_url(text: str) -> str | None:
    """اولین لینک معتبر را از متن استخراج و تمیز می‌کند."""
    match = URL_RE.search(text or "")
    if not match:
        return None
    url = match.group(0).rstrip(".,;:!?)\"]}'")
    return url


def detect_platform(url: str) -> str | None:
    """'youtube' یا 'instagram' یا None."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None

    if host in YOUTUBE_HOSTS or host.endswith(".youtube.com"):
        return "youtube"
    if host in INSTAGRAM_HOSTS or host.endswith(".instagram.com"):
        return "instagram"
    return None


def is_instagram_story(url: str) -> bool:
    return "/stories/" in url.lower()


def is_instagram_carousel_hint(url: str) -> bool:
    return "/p/" in url.lower()


# ---------------------------------------------------------------------------
# نمایش حجم
# ---------------------------------------------------------------------------


def human_size(num_bytes: int | float | None) -> str:
    if not num_bytes or num_bytes <= 0:
        return "نامشخص"
    size = float(num_bytes)
    for unit in ("بایت", "کیلوبایت", "مگابایت", "گیگابایت"):
        if size < 1024 or unit == "گیگابایت":
            if unit == "بایت":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} گیگابایت"


def human_duration(seconds: int | float | None) -> str:
    if not seconds or seconds <= 0:
        return "نامشخص"
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


# ---------------------------------------------------------------------------
# مدیریت فایل‌های موقت
# ---------------------------------------------------------------------------


def safe_rmtree(path: Path, retries: int = 3, delay: float = 0.5) -> None:
    """حذف پوشه موقت با چند بار تلاش (ویندوز ممکن است فایل را قفل کند)."""
    if not path.exists():
        return
    for attempt in range(1, retries + 1):
        try:
            shutil.rmtree(path, ignore_errors=False)
            return
        except (PermissionError, OSError) as exc:
            if attempt == retries:
                logger.warning("حذف پوشه موقت ناموفق بود: %s (%s)", path, exc)
                shutil.rmtree(path, ignore_errors=True)
                return
            time.sleep(delay * attempt)


def collect_media_files(directory: Path) -> list[Path]:
    """همه فایل‌های رسانه‌ای داخل پوشه، مرتب‌شده."""
    if not directory.exists():
        return []
    files = [
        p
        for p in directory.rglob("*")
        if p.is_file() and not p.name.endswith((".part", ".ytdl", ".tmp"))
    ]
    return sorted(files, key=lambda p: p.name)


def clean_old_downloads(downloads_dir: Path, max_age_hours: int = 6) -> int:
    """پوشه‌های موقت قدیمی‌تر از حد مشخص را پاک می‌کند."""
    if not downloads_dir.exists():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for child in downloads_dir.iterdir():
        try:
            if child.stat().st_mtime < cutoff:
                if child.is_dir():
                    safe_rmtree(child)
                else:
                    child.unlink(missing_ok=True)
                removed += 1
        except OSError as exc:
            logger.debug("پاک‌سازی %s ناموفق: %s", child, exc)
    return removed
