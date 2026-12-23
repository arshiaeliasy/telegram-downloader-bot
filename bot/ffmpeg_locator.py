"""پیدا کردن ffmpeg/ffprobe.

ترتیب جست‌وجو:
  1) پوشه `tools/` پروژه (نسخه قابل‌حمل — ویندوز/لینوکس)
  2) PATH سیستم (مثلاً apt install ffmpeg)
  3) بسته `imageio-ffmpeg` (ffmpeg داخل خود پکیج pip — برای هاست‌های بدون apt)

نکته: برای ادغام ویدئو+صدا فقط ffmpeg لازم است؛ ffprobe اختیاری است و
فقط برای خواندن عرض/ارتفاع/مدت استفاده می‌شود.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = PROJECT_ROOT / "tools"

_FFMPEG_NAMES = ("ffmpeg.exe", "ffmpeg") if os.name == "nt" else ("ffmpeg",)
_FFPROBE_NAMES = ("ffprobe.exe", "ffprobe") if os.name == "nt" else ("ffprobe",)


def _runs(binary: str) -> bool:
    try:
        subprocess.run(
            [binary, "-version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _search(name: str, names: tuple[str, ...]) -> str | None:
    """بررسی پوشه tools و سپس PATH."""
    if TOOLS_DIR.exists():
        for candidate in names:
            path = TOOLS_DIR / candidate
            if path.is_file():
                return str(path)
    return shutil.which(name)


def _imageio_ffmpeg() -> str | None:
    """ffmpeg داخل بسته pip (بدون نیاز به نصب سیستمی)."""
    try:
        import imageio_ffmpeg

        path = imageio_ffmpeg.get_ffmpeg_exe()
        if path and Path(path).is_file():
            return path
    except Exception as exc:  # noqa: BLE001 - بسته نصب نیست
        logger.debug("imageio-ffmpeg در دسترس نیست: %s", exc)
    return None


@lru_cache(maxsize=1)
def ffmpeg_path() -> str | None:
    found = _search("ffmpeg", _FFMPEG_NAMES)
    if found:
        return found
    return _imageio_ffmpeg()


@lru_cache(maxsize=1)
def ffprobe_path() -> str | None:
    return _search("ffprobe", _FFPROBE_NAMES)


@lru_cache(maxsize=1)
def ffmpeg_location() -> str | None:
    """پوشه‌ای که yt-dlp باید دنبال ffmpeg بگردد، یا None اگر نبود."""
    path = ffmpeg_path()
    if path:
        return str(Path(path).parent)
    probe = ffprobe_path()
    if probe:
        return str(Path(probe).parent)
    return None


@lru_cache(maxsize=1)
def available() -> bool:
    """آیا ffmpeg قابل اجرا است؟ (برای ادغام و MP3 کافی است)"""
    path = ffmpeg_path()
    if not path:
        return False
    if _runs(path):
        return True
    logger.debug("اجرای %s ناموفق بود", path)
    return False


@lru_cache(maxsize=1)
def has_ffprobe() -> bool:
    """آیا ffprobe هست؟ (فقط برای خواندن مشخصات ویدئو)"""
    path = ffprobe_path()
    return bool(path and _runs(path))


def ensure_on_path() -> None:
    """پوشه tools را به PATH فرآیند اضافه می‌کند تا subprocessها هم پیدا کنند."""
    if not TOOLS_DIR.is_dir():
        return
    current = os.environ.get("PATH", "")
    tools = str(TOOLS_DIR)
    if tools not in current.split(os.pathsep):
        os.environ["PATH"] = tools + os.pathsep + current
        logger.debug("پوشه tools به PATH اضافه شد: %s", tools)


def describe() -> str:
    """توضیح کوتاه وضعیت ffmpeg برای لاگ/بررسی سلامت."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return "پیدا نشد"
    origin = "tools" if str(TOOLS_DIR) in ffmpeg else ("PATH" if shutil.which("ffmpeg") == ffmpeg else "pip")
    probe = "دارد" if has_ffprobe() else "ندارد"
    return f"{origin} — ffprobe {probe}"