"""بارگذاری و اعتبارسنجی تنظیمات برنامه از فایل .env یا متغیرهای محیطی"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# ریشه کد = پوشه‌ای که main.py در آن است
BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def _detect_data_root() -> Path:
    """پوشه پایدار برای دیتابیس، لاگ و فایل‌های موقت.

    روی هاست‌هایی مثل FadeHost پوشه کد در هر دیپلوی جایگزین می‌شود و فقط
    `/data` باقی می‌ماند. ترتیب اولویت:
      1) متغیر محیطی DATA_DIR
      2) پوشه /data اگر قابل نوشتن باشد (لینوکس)
      3) پوشه پروژه (اجرای محلی)
    """
    raw = os.getenv("DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()

    if os.name != "nt":
        candidate = Path("/data")
        if candidate.is_dir():
            try:
                probe = candidate / ".write-test"
                probe.write_text("", encoding="utf-8")
                probe.unlink()
                return candidate
            except OSError:
                pass
    return BASE_DIR


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_list(name: str) -> list[int]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return []
    result: list[int] = []
    for part in raw.replace("،", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            result.append(int(part))
    return result


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on", "بله", "فعال"}


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: list[int] = field(default_factory=list)

    max_upload_mb: int = 50
    max_filesize_mb: int = 0
    download_timeout: int = 600
    max_concurrent_downloads: int = 3
    daily_limit_per_user: int = 20

    instagram_cookies_file: str = ""
    youtube_cookies_file: str = ""
    proxy_url: str = ""
    log_level: str = "INFO"

    # ---- رفتار در گروه‌ها ------------------------------------------------
    group_auto_download: bool = True
    group_auto_quality: str = "best"
    group_cooldown_seconds: int = 60
    group_max_concurrent: int = 2
    group_silent: bool = False

    base_dir: Path = BASE_DIR          # پوشه کد (فقط خواندنی روی هاست)
    data_root: Path = BASE_DIR         # پوشه پایدار (خواندنی/نوشتنی)

    @property
    def downloads_dir(self) -> Path:
        return self.data_root / "downloads"

    @property
    def data_dir(self) -> Path:
        return self.data_root / "data"

    @property
    def logs_dir(self) -> Path:
        return self.data_root / "logs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bot.db"

    def _resolve_cookies(self, value: str) -> Path | None:
        """مسیر مطلق فایل کوکی، فقط اگر وجود داشته باشد."""
        if not value:
            return None
        path = Path(value)
        if path.is_absolute():
            return path if path.exists() else None
        for root in (self.data_root, self.base_dir):
            candidate = root / path
            if candidate.exists():
                return candidate
        return None

    def cookies_path_for(self, platform: str) -> Path | None:
        """فایل کوکی مناسب همان پلتفرم.

        برای پلتفرم ناشناخته هیچ کوکیای فرستاده نمیشود تا کوکی یک سایت
        اشتباهاً به سایت دیگر داده نشود.
        """
        if platform == "youtube":
            return self._resolve_cookies(self.youtube_cookies_file)
        if platform == "instagram":
            return self._resolve_cookies(self.instagram_cookies_file)
        return None

    @property
    def cookies_path(self) -> Path | None:
        """هر فایل کوکی‌ای که تنظیم شده باشد (برای لاگ و بررسی سلامت)."""
        return self._resolve_cookies(self.instagram_cookies_file) or self._resolve_cookies(
            self.youtube_cookies_file
        )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_filesize_bytes(self) -> int:
        """سقف حجم دانلود.

        اگر MAX_FILESIZE_MB صفر باشد، ۴ برابر سقف ارسال تلگرام در نظر گرفته
        می‌شود تا وقتی کیفیت پایین‌تر وجود دارد، دانلود بی‌فایده انجام نشود.
        """
        if self.max_filesize_mb > 0:
            return self.max_filesize_mb * 1024 * 1024
        return self.max_upload_mb * 4 * 1024 * 1024

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    def ensure_dirs(self) -> None:
        for directory in (self.downloads_dir, self.data_dir, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)


def _get_token() -> str:
    """توکن را از BOT_TOKEN یا TELEGRAM_BOT_TOKEN می‌خواند.

    FadeHost و بعضی هاست‌های دیگر از نام TELEGRAM_BOT_TOKEN استفاده می‌کنند.
    """
    for name in ("BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def load_settings() -> Settings:
    data_root = _detect_data_root()

    settings = Settings(
        bot_token=_get_token(),
        admin_ids=_get_list("ADMIN_IDS") or _get_list("ADMINS"),
        max_upload_mb=_get_int("MAX_UPLOAD_MB", 50),
        max_filesize_mb=_get_int("MAX_FILESIZE_MB", 0),
        download_timeout=_get_int("DOWNLOAD_TIMEOUT", 600),
        max_concurrent_downloads=_get_int("MAX_CONCURRENT_DOWNLOADS", 3),
        daily_limit_per_user=_get_int("DAILY_LIMIT_PER_USER", 20),
        instagram_cookies_file=(
            os.getenv("INSTAGRAM_COOKIES_FILE", "").strip()
            or os.getenv("COOKIES_FILE", "").strip()
        ),
        youtube_cookies_file=(
            os.getenv("YOUTUBE_COOKIES_FILE", "").strip()
            or os.getenv("YT_COOKIES_FILE", "").strip()
        ),
        proxy_url=os.getenv("PROXY_URL", "").strip(),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        group_auto_download=_get_bool("GROUP_AUTO_DOWNLOAD", True),
        group_auto_quality=(os.getenv("GROUP_AUTO_QUALITY", "best").strip().lower() or "best"),
        group_cooldown_seconds=_get_int("GROUP_COOLDOWN_SECONDS", 60),
        group_max_concurrent=_get_int("GROUP_MAX_CONCURRENT", 2),
        group_silent=_get_bool("GROUP_SILENT", False),
        data_root=data_root,
    )
    settings.ensure_dirs()
    return settings


settings = load_settings()

_PLACEHOLDER_HINTS = ("123456789:", "AAAA")


def validate() -> list[str]:
    """خطاهای پیکربندی را برمی‌گرداند. لیست خالی = همه چیز درست است."""
    errors: list[str] = []
    token = settings.bot_token
    if not token:
        errors.append(
            "توکن ربات تنظیم نشده است. متغیر BOT_TOKEN (یا TELEGRAM_BOT_TOKEN) را وارد کنید."
        )
    elif token.startswith("123456789:") or "AAAAAAAA" in token:
        errors.append(
            "توکن ربات همان مقدار نمونه است. توکن واقعی @BotFather را وارد کنید."
        )
    elif not token.split(":")[0].isdigit() or ":" not in token:
        errors.append("فرمت BOT_TOKEN درست نیست (باید شبیه 123456789:AAH... باشد).")
    if not settings.admin_ids:
        errors.append("ADMIN_IDS خالی است؛ حداقل یک آیدی ادمین وارد کنید.")
    return errors
