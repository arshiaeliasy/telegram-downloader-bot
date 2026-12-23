"""سرویس دانلود بر پایه yt-dlp.

همه فراخوانی‌های yt-dlp مسدودکننده (blocking) هستند، بنابراین هر کدام
داخل ``asyncio.to_thread`` اجرا می‌شوند تا event loop ربات قفل نشود.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp

from ..config import settings
from ..ffmpeg_locator import available as ffmpeg_available
from ..ffmpeg_locator import ffmpeg_location
from ..utils import collect_media_files, detect_platform, human_duration, human_size

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# مدل‌های داده
# ---------------------------------------------------------------------------


@dataclass
class QualityPreset:
    key: str
    label: str
    format_spec: str
    kind: str = "video"  # video | audio
    needs_merge: bool = False


QUALITY_PRESETS: dict[str, QualityPreset] = {
    "best": QualityPreset(
        key="best",
        label="🎬 بهترین کیفیت موجود",
        format_spec="bestvideo*+bestaudio/best",
        needs_merge=True,
    ),
    "1080": QualityPreset(
        key="1080",
        label="📺 1080p (Full HD)",
        format_spec="bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        needs_merge=True,
    ),
    "720": QualityPreset(
        key="720",
        label="📺 720p (HD)",
        format_spec="bestvideo[height<=720]+bestaudio/best[height<=720]",
        needs_merge=True,
    ),
    "480": QualityPreset(
        key="480",
        label="📱 480p",
        format_spec="bestvideo[height<=480]+bestaudio/best[height<=480]",
        needs_merge=True,
    ),
    "360": QualityPreset(
        key="360",
        label="📱 360p (سبک)",
        format_spec="bestvideo[height<=360]+bestaudio/best[height<=360]",
        needs_merge=True,
    ),
    "audio": QualityPreset(
        key="audio",
        label="🎵 فقط صدا (MP3)",
        format_spec="bestaudio/best",
        kind="audio",
    ),
}

DEFAULT_PRESET_ORDER = ["best", "1080", "720", "480", "360", "audio"]

# ترتیب نزولی کیفیت ویدئو؛ برای بازگشت خودکار به کیفیت پایین‌تر
DOWNLOAD_FALLBACK_CHAIN = ["best", "1080", "720", "480", "360", "audio"]


@dataclass
class MediaInfo:
    """اطلاعات استخراج‌شده از لینک، پیش از دانلود."""

    url: str
    platform: str
    title: str = "بدون عنوان"
    uploader: str = ""
    duration: int | None = None
    thumbnail: str | None = None
    view_count: int | None = None
    is_playlist: bool = False
    entry_count: int = 1
    webpage_url: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def caption(self) -> str:
        lines = [f"<b>{_escape(self.title)}</b>"]
        meta: list[str] = []
        if self.uploader:
            meta.append(f"👤 {_escape(self.uploader)}")
        if self.duration:
            meta.append(f"⏱ {human_duration(self.duration)}")
        if self.entry_count > 1:
            meta.append(f"📦 {self.entry_count} آیتم")
        if meta:
            lines.append(" | ".join(meta))
        return "\n".join(lines)


@dataclass
class DownloadResult:
    ok: bool
    files: list[Path] = field(default_factory=list)
    title: str = ""
    error: str = ""
    total_bytes: int = 0

    @property
    def size(self) -> int:
        if self.total_bytes:
            return self.total_bytes
        return sum(f.stat().st_size for f in self.files if f.exists())


def _escape(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


# ---------------------------------------------------------------------------
# خطاهای قابل‌نمایش به کاربر
# ---------------------------------------------------------------------------


class FileTooLarge(Exception):
    """فایل از سقف مجاز بزرگ‌تر است."""

    def __init__(self, estimated: int, limit: int):
        self.estimated = estimated
        self.limit = limit
        super().__init__(f"{estimated} > {limit}")


def estimate_size(info: dict) -> int:
    """تخمین حجم یک فرمت یا یک دانلود کامل."""
    if not info:
        return 0

    size = int(info.get("filesize") or 0)
    if size:
        return size
    size = int(info.get("filesize_approx") or 0)
    if size:
        return size

    # مجموع ویدئو + صدا
    total = 0
    for key in ("requested_formats", "requested_downloads"):
        parts = info.get(key)
        if parts:
            for part in parts:
                total += estimate_size(part)
    if total:
        return total

    duration = info.get("duration") or 0
    bitrate = info.get("tbr") or info.get("vbr") or info.get("abr") or 0
    if duration and bitrate:
        # بیت‌ریت بر حسب کیلوبیت بر ثانیه است
        return int(duration * bitrate * 1000 / 8)
    return 0


# پیام یکسان برای «فایل بزرگ‌تر از سقف» تا هندلر بتواند تشخیص دهد
TOO_LARGE_MESSAGE = "فایل بزرگ‌تر از سقف مجاز است."


class DownloadError(Exception):
    """خطای دانلود با پیام مناسب برای نمایش به کاربر."""


_FRIENDLY_ERRORS: list[tuple[tuple[str, ...], str]] = [
    # ترتیب مهم است: خاص‌ترین الگوها اول بررسی می‌شوند
    # (الگوهای ورود/کوکی در friendly_error و بر اساس پلتفرم مدیریت می‌شوند)
    (
        ("age-restricted", "confirm your age", "age restricted"),
        "این ویدئو محدودیت سنی دارد و بدون ورود به حساب قابل دانلود نیست.",
    ),
    (
        ("available in your country", "available in your region", "geo-restricted",
         "geo restricted", "blocked in your country", "not available in your region"),
        "این محتوا در منطقه شما در دسترس نیست (محدودیت جغرافیایی).",
    ),
    (
        ("requested format", "no video formats", "format is not available"),
        "کیفیت درخواستی برای این لینک موجود نیست. کیفیت دیگری را امتحان کنید.",
    ),
    (
        ("is private", "private video", "unavailable video", "has been removed",
         "no longer available", "content is not available", "not available"),
        "این محتوا خصوصی یا حذف‌شده است و قابل دانلود نیست.",
    ),
    (
        ("unsupported url", "is not a valid url"),
        "این لینک پشتیبانی نمی‌شود.",
    ),
    (
        ("timed out", "timeout"),
        "زمان دانلود به پایان رسید. لینک کوتاه‌تری را امتحان کنید.",
    ),
]


_LOGIN_HINTS = (
    "sign in", "login required", "rate-limit", "empty media response",
    "cookies", "not a bot", "bot check", "confirm you're not a bot",
    "confirm you’re not a bot",
)


def friendly_error(raw: str, platform: str = "") -> str:
    """پیام خطای قابل‌فهم برای کاربر.

    پیام ورود/کوکی برای هر پلتفرم متفاوت است، چون روی سرورهای اجاره‌ای
    یوتیوب معمولاً «تأیید کنید ربات نیستید» می‌دهد و اینستاگرام «کوکی لازم است».
    """
    low = (raw or "").lower()

    if any(k in low for k in _LOGIN_HINTS):
        if platform == "youtube":
            return (
                "یوتیوب درخواست را «ربات» تشخیص داد. فایل کوکی یوتیوب "
                "(YOUTUBE_COOKIES_FILE) را تنظیم کنید یا از پروکسی استفاده کنید."
            )
        if platform == "instagram":
            return "اینستاگرام اجازه دسترسی نداد. باید فایل کوکی (cookies.txt) تنظیم شود."
        return "این محتوا نیاز به ورود به حساب دارد. فایل کوکی را تنظیم کنید."

    for keywords, message in _FRIENDLY_ERRORS:
        if any(k in low for k in keywords):
            return message
    return "دانلود ناموفق بود. لطفاً بعداً دوباره تلاش کنید."


# ---------------------------------------------------------------------------
# سرویس دانلود
# ---------------------------------------------------------------------------

ProgressCallback = Callable[[dict], None]


class QualitySelection:
    """نتیجه انتخاب فرمت پیش از دانلود."""

    def __init__(
        self,
        *,
        format_id: str | None = None,
        estimated: int = 0,
        title: str = "",
        error: str | None = None,
    ) -> None:
        self.format_id = format_id
        self.estimated = estimated
        self.title = title
        self.error = error

    @property
    def ok(self) -> bool:
        return self.error is None


def _selector_candidates(built_selector, info: dict, preset: QualityPreset) -> list[dict]:
    """فرمت‌های منتخب yt-dlp برای این کیفیت (بدون دانلود)."""
    try:
        return list(built_selector({"formats": info.get("formats") or []}))
    except Exception as exc:  # noqa: BLE001
        logger.debug("انتخاب فرمت ناموفق (%s): %s", preset.key, exc)
        return []


class DownloaderService:
    def __init__(self, cfg=None) -> None:
        self._settings = cfg if cfg is not None else settings
        self._semaphore = asyncio.Semaphore(max(1, self._settings.max_concurrent_downloads))

    # -- ساخت گزینه‌های yt-dlp -------------------------------------------
    def _base_options(self, *, platform: str = "unknown", quiet: bool = True) -> dict:
        opts: dict = {
            "quiet": quiet,
            "no_warnings": quiet,
            "noprogress": True,
            "noplaylist": True,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "ignoreerrors": False,
            "nocheckcertificate": True,
            "cachedir": str(self._settings.data_dir / "ytdlp-cache"),
            "paths": {"home": str(self._settings.downloads_dir)},
            "outtmpl": {"default": "%(title).120B [%(id)s].%(ext)s"},
            "restrictfilenames": False,
            "windowsfilenames": True,
            "trim_file_name": 120,
            "consoletitle": False,
        }
        if self._settings.proxy_url:
            opts["proxy"] = self._settings.proxy_url
        cookies = self._settings.cookies_path_for(platform)
        if cookies:
            opts["cookiefile"] = str(cookies)
        location = ffmpeg_location()
        if location:
            opts["ffmpeg_location"] = location
        return opts

    @staticmethod
    def _http_headers(platform: str) -> dict:
        if platform == "instagram":
            return {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            }
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        }

    # -- استخراج اطلاعات --------------------------------------------------
    def _extract_sync(self, url: str) -> MediaInfo:
        platform = detect_platform(url) or "unknown"
        opts = self._base_options(platform=platform)
        opts.update(
            {
                "skip_download": True,
                "extract_flat": False,
                "http_headers": self._http_headers(platform),
            }
        )
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadError(friendly_error(str(exc), platform)) from exc
        except Exception as exc:  # noqa: BLE001 - پیام نهایی برای کاربر
            logger.exception("خطای غیرمنتظره در استخراج اطلاعات")
            raise DownloadError(friendly_error(str(exc), platform)) from exc

        if info is None:
            raise DownloadError("اطلاعاتی برای این لینک پیدا نشد.")

        entries = info.get("entries")
        is_playlist = entries is not None
        entry_list = list(entries) if is_playlist else []
        first = entry_list[0] if entry_list else info

        return MediaInfo(
            url=url,
            platform=platform,
            title=info.get("title") or first.get("title") or "بدون عنوان",
            uploader=info.get("uploader") or info.get("channel") or first.get("uploader") or "",
            duration=info.get("duration") or first.get("duration"),
            thumbnail=info.get("thumbnail") or first.get("thumbnail"),
            view_count=info.get("view_count"),
            is_playlist=is_playlist,
            entry_count=len(entry_list) if is_playlist else 1,
            webpage_url=info.get("webpage_url") or url,
            raw=info,
        )

    async def extract_info(self, url: str) -> MediaInfo:
        async with self._semaphore:
            return await asyncio.wait_for(
                asyncio.to_thread(self._extract_sync, url),
                timeout=min(self._settings.download_timeout, 180),
            )

    # -- لیست کیفیت‌های موجود --------------------------------------------
    @staticmethod
    def available_quality_keys(info: MediaInfo) -> list[str]:
        """کیفیت‌هایی که واقعاً برای این لینک وجود دارند (بر اساس ارتفاع فرمت‌ها)."""
        raw = info.raw or {}
        formats = raw.get("formats") or []

        if info.platform == "instagram":
            # اینستاگرام معمولاً یک فایل آماده دارد؛ انتخاب کیفیت معنا ندارد.
            if raw.get("entries"):
                raw = list(raw["entries"])[0] or {}
                formats = raw.get("formats") or []
            if not formats:
                return ["best"]

        heights = {
            f.get("height")
            for f in formats
            if isinstance(f, dict) and f.get("height")
        }
        has_audio = any(
            isinstance(f, dict) and f.get("acodec") not in (None, "none") for f in formats
        )

        keys: list[str] = ["best"]
        for key in ("1080", "720", "480", "360"):
            threshold = int(key)
            if any(h >= threshold for h in heights):
                keys.append(key)
        if has_audio:
            keys.append("audio")
        return keys

    @staticmethod
    def quality_keyboard_rows(keys: list[str]) -> list[tuple[str, str]]:
        return [
            (QUALITY_PRESETS[k].key, QUALITY_PRESETS[k].label)
            for k in keys
            if k in QUALITY_PRESETS
        ]

    # -- دانلود ----------------------------------------------------------
    def _build_download_opts(
        self,
        preset: QualityPreset,
        out_dir: Path,
        platform: str,
        hook,
        *,
        format_id: str | None = None,
        allow_merge: bool = True,
    ) -> dict:
        opts = self._base_options(platform=platform)
        opts.update(
            {
                "format": format_id or preset.format_spec,
                "paths": {"home": str(out_dir)},
                "outtmpl": {"default": "%(title).120B [%(id)s].%(ext)s"},
                "progress_hooks": [hook],
                "http_headers": self._http_headers(platform),
                "overwrites": True,
                "noplaylist": True,
            }
        )
        if preset.kind == "audio":
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        elif preset.needs_merge and allow_merge:
            opts["merge_output_format"] = "mp4"
        return opts

    def _select_format_sync(
        self,
        url: str,
        preset: QualityPreset,
        platform: str,
        *,
        max_bytes: int,
    ) -> tuple[QualitySelection, dict | None]:
        """فرمت مناسب را انتخاب می‌کند و حجمش را قبل از دانلود می‌سنجد.

        Returns:
            (انتخاب، اطلاعات استخراج‌شده) — اگر خطا رخ دهد اطلاعات None است.
        """
        opts = self._base_options(platform=platform)
        opts.update(
            {
                "format": preset.format_spec,
                "http_headers": self._http_headers(platform),
                "noplaylist": True,
                "skip_download": True,
            }
        )
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not isinstance(info, dict):
                    return QualitySelection(error="اطلاعات این لینک خوانده نشد."), None
                ydl.sort_formats(info)
                selector = ydl.build_format_selector(preset.format_spec)
                candidates = _selector_candidates(selector, info, preset)
        except yt_dlp.utils.DownloadError as exc:
            return QualitySelection(error=friendly_error(str(exc), platform)), None
        except Exception as exc:  # noqa: BLE001
            logger.exception("خطا در انتخاب فرمت")
            return QualitySelection(error=friendly_error(str(exc), platform)), None

        if not candidates:
            return QualitySelection(error="کیفیتی برای این لینک پیدا نشد."), info

        title = info.get("title") or ""

        # اولین فرمتی که حجمش زیر سقف است
        for fmt in candidates:
            estimated = estimate_size(fmt)
            format_id = fmt.get("format_id")
            if not format_id:
                continue
            if estimated and estimated > max_bytes:
                logger.info(
                    "فرمت %s (%s) از سقف %s بزرگ‌تر است؛ فرمت بعدی",
                    format_id,
                    human_size(estimated),
                    human_size(max_bytes),
                )
                continue
            return (
                QualitySelection(format_id=format_id, estimated=estimated, title=title),
                info,
            )

        # هیچ فرمتی جا نشد: کوچک‌ترین را با بهترین تخمین برگردان و خطا بده
        smallest = min(
            (f for f in candidates if f.get("format_id")),
            key=estimate_size,
            default=None,
        )
        estimated = estimate_size(smallest) if smallest else 0
        return QualitySelection(error=TOO_LARGE_MESSAGE, estimated=estimated), info

    def _download_sync(
        self,
        url: str,
        preset: QualityPreset,
        out_dir: Path,
        progress_cb: ProgressCallback | None,
        cancel_check: Callable[[], bool] | None,
    ) -> DownloadResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        platform = detect_platform(url) or "unknown"
        limit = self._settings.max_filesize_bytes

        def hook(status: dict) -> None:
            if cancel_check and cancel_check():
                raise yt_dlp.utils.DownloadError("cancelled by user")
            if progress_cb and status.get("status") == "downloading":
                progress_cb(status)

        # مرحله ۱: انتخاب فرمت و سنجش حجم، پیش از دانلود
        selection, info = self._select_format_sync(
            url, preset, platform, max_bytes=limit
        )
        if not selection.ok:
            return DownloadResult(
                ok=False, error=selection.error, total_bytes=selection.estimated
            )
        logger.info(
            "فرمت انتخابی %s — تخمین حجم %s",
            selection.format_id,
            human_size(selection.estimated) if selection.estimated else "نامشخص",
        )

        # مرحله ۲: دانلود همان فرمت
        opts = self._build_download_opts(
            preset, out_dir, platform, hook, format_id=selection.format_id
        )

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as exc:
            message = str(exc)
            if "cancelled by user" in message.lower():
                return DownloadResult(ok=False, error="دانلود توسط کاربر لغو شد.")

            # نبودن ffmpeg برای ادغام → فرمت ترکیبی آماده
            if preset.needs_merge and not ffmpeg_available():
                logger.info("ادغام ممکن نشد؛ تلاش دوباره با فرمت ترکیبی آماده")
                retry = self._build_download_opts(
                    preset, out_dir, platform, hook, allow_merge=False
                )
                retry.pop("postprocessors", None)
                retry["format"] = "best[ext=mp4]/best"
                try:
                    with yt_dlp.YoutubeDL(retry) as ydl2:
                        info = ydl2.extract_info(url, download=True)
                except Exception as retry_exc:  # noqa: BLE001
                    logger.warning("تلاش دوباره هم ناموفق بود: %s", retry_exc)
                    return DownloadResult(ok=False, error=friendly_error(message, platform))
            else:
                return DownloadResult(ok=False, error=friendly_error(message, platform))
        except Exception as exc:  # noqa: BLE001
            logger.exception("خطای غیرمنتظره در دانلود")
            return DownloadResult(ok=False, error=friendly_error(str(exc), platform))

        files = collect_media_files(out_dir)
        if not files:
            return DownloadResult(ok=False, error="فایلی پس از دانلود پیدا نشد.")

        actual = sum(f.stat().st_size for f in files)
        title = (info or {}).get("title") or selection.title or files[0].stem

        # مرحله ۳: اگر خروجی واقعی از سقف بزرگ‌تر شد، کیفیت پایین‌تر امتحان شود
        if actual > limit:
            logger.info(
                "خروجی نهایی %s از سقف %s بزرگ‌تر شد",
                human_size(actual),
                human_size(limit),
            )
            return DownloadResult(ok=False, error=TOO_LARGE_MESSAGE, total_bytes=actual)

        return DownloadResult(
            ok=True,
            files=files,
            title=title,
            total_bytes=max(actual, selection.estimated),
        )

    async def download(
        self,
        url: str,
        quality_key: str,
        job_dir: Path,
        progress_cb: ProgressCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> DownloadResult:
        preset = QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["best"])
        async with self._semaphore:
            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(
                        self._download_sync, url, preset, job_dir, progress_cb, cancel_check
                    ),
                    timeout=self._settings.download_timeout,
                )
            except asyncio.TimeoutError:
                return DownloadResult(
                    ok=False,
                    error=f"زمان دانلود بیش از {self._settings.download_timeout} ثانیه شد و لغو گردید.",
                )


downloader = DownloaderService()
