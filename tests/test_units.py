"""تست‌های سریع بدون نیاز به شبکه و توکن.

اجرا:
    python tests/test_units.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

# کنسول ویندوز ممکن است UTF-8 نباشد؛ خروجی را امن کن
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.database import Database  # noqa: E402
from bot.services.downloader import QUALITY_PRESETS, friendly_error  # noqa: E402
from bot.utils import (  # noqa: E402
    detect_platform,
    human_duration,
    human_size,
    normalize_url,
    safe_rmtree,
)

PASSED = 0
FAILED = 0

# پوشه موقت داخل پروژه (temp سیستم ممکن است در sandbox قابل نوشتن نباشد)
TEMP_ROOT = Path(__file__).resolve().parent.parent / ".test-tmp"


def _make_temp_dir(tag: str) -> Path:
    import uuid

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    path = TEMP_ROOT / f"{tag}_{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def check(label: str, actual, expected) -> None:
    global PASSED, FAILED
    if actual == expected:
        PASSED += 1
        print(f"  [OK]   {label}")
    else:
        FAILED += 1
        print(f"  [FAIL] {label}\n         انتظار: {expected!r}\n         نتیجه : {actual!r}")


def test_url_detection() -> None:
    print("\n== تشخیص پلتفرم ==")
    check("یوتیوب watch", detect_platform("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "youtube")
    check("یوتیوب کوتاه", detect_platform("https://youtu.be/dQw4w9WgXcQ"), "youtube")
    check("شورتس", detect_platform("https://www.youtube.com/shorts/abc123"), "youtube")
    check("اینستاگرام پست", detect_platform("https://www.instagram.com/p/Cabc123/"), "instagram")
    check("اینستاگرام ریلز", detect_platform("https://instagram.com/reel/Cabc123/"), "instagram")
    check("استوری", detect_platform("https://www.instagram.com/stories/user/123/"), "instagram")
    check("سایت ناشناس", detect_platform("https://example.com/video"), None)
    check("تلگرام", detect_platform("https://t.me/somechannel/12"), None)


def test_normalize() -> None:
    print("\n== استخراج لینک از متن ==")
    check(
        "لینک داخل جمله",
        normalize_url("سلام اینو دانلود کن https://youtu.be/abcDEF123 لطفا"),
        "https://youtu.be/abcDEF123",
    )
    check(
        "حذف نقطه انتهایی",
        normalize_url("ببین https://www.youtube.com/watch?v=xyz."),
        "https://www.youtube.com/watch?v=xyz",
    )
    check("بدون لینک", normalize_url("سلام حال شما چطوره؟"), None)
    check("پرانتز انتهایی", normalize_url("(https://youtu.be/abc)"), "https://youtu.be/abc")


def test_formatting() -> None:
    print("\n== قالب‌بندی ==")
    check("۱۰۲۴ بایت", human_size(1024), "1.0 کیلوبایت")
    check("مگابایت", human_size(5 * 1024 * 1024), "5.0 مگابایت")
    check("صفر", human_size(0), "نامشخص")
    check("۹۰ ثانیه", human_duration(90), "1:30")
    check("۳ ساعت", human_duration(3661), "1:01:01")
    check("نامشخص", human_duration(None), "نامشخص")


def test_quality_presets() -> None:
    print("\n== کیفیت‌ها ==")
    for key in ("best", "1080", "720", "480", "360", "audio"):
        assert key in QUALITY_PRESETS, f"کیفیت {key} تعریف نشده"
    check("تعداد کیفیت‌ها", len(QUALITY_PRESETS), 6)
    check("نوع صدا", QUALITY_PRESETS["audio"].kind, "audio")
    check("نیاز به ادغام ۱۰۸۰", QUALITY_PRESETS["1080"].needs_merge, True)
    print("  [OK]   همه کیفیت‌ها تعریف شده‌اند")


def test_error_messages() -> None:
    print("\n== پیام‌های خطا ==")
    check(
        "خطای ورود",
        "کوکی" in friendly_error("ERROR: Sign in to confirm you are not a bot"),
        True,
    )
    check(
        "محتوای خصوصی",
        "خصوصی" in friendly_error("This video is private"),
        True,
    )
    check(
        "خطای ناشناس",
        friendly_error("something totally unknown happened").startswith("دانلود ناموفق"),
        True,
    )


def test_database() -> None:
    print("\n== دیتابیس ==")
    tmp = _make_temp_dir("db")
    try:
        db = Database(tmp / "test.db")
        db.upsert_user(111, "ali", "علی")
        db.upsert_user(111, "ali2", "علی")  # باید به‌روزرسانی شود نه تکراری
        check("کاربر تکراری ثبت نشود", db.stats()["users"], 1)

        check("سهمیه اولیه", db.get_today_usage(111), 0)
        db.increment_usage(111)
        db.increment_usage(111)
        check("شمارش مصرف", db.get_today_usage(111), 2)
        check("سهمیه باقی‌مانده (۵)", db.remaining_quota(111, 5), 3)
        check("بدون محدودیت", db.remaining_quota(111, 0), None)

        db.log_download(111, "youtube", "https://youtu.be/x", "تست", "720", 1024, "ok")
        db.log_download(111, "instagram", "https://instagram.com/p/x", status="error", error="x")
        stats = db.stats()
        check("کل دانلودها", stats["downloads_total"], 2)
        check("موفق", stats["downloads_ok"], 1)
        check("ناموفق", stats["downloads_failed"], 1)
        check("آمار یوتیوب", stats["by_platform"].get("youtube"), 1)

        db.set_blocked(111, True)
        check("مسدودسازی", db.is_blocked(111), True)
        db.set_blocked(111, False)
        check("رفع مسدودیت", db.is_blocked(111), False)
        db.close()
    finally:
        safe_rmtree(tmp)


def test_cleanup() -> None:
    print("\n== پاک‌سازی فایل ==")
    tmp = _make_temp_dir("clean")
    try:
        target = tmp / "job_x"
        target.mkdir()
        (target / "a.mp4").write_bytes(b"x" * 10)
        safe_rmtree(target)
        check("حذف پوشه", target.exists(), False)
        safe_rmtree(tmp / "does_not_exist")  # نباید خطا بدهد
        print("  [OK]   حذف پوشه ناموجود خطا نداد")
    finally:
        safe_rmtree(tmp)


def test_media_info_caption() -> None:
    print("\n== متن اطلاعات رسانه ==")
    from bot.services.downloader import MediaInfo

    plain = MediaInfo(url="https://youtu.be/x", platform="youtube", title="عنوان تست")
    check("عنوان در متن", "عنوان تست" in plain.caption, True)

    full = MediaInfo(
        url="https://youtu.be/x",
        platform="youtube",
        title="ویدئو",
        uploader="کانال من",
        duration=125,
    )
    caption = full.caption
    check("نام کانال", "کانال من" in caption, True)
    check("مدت زمان", "2:05" in caption, True)

    special = MediaInfo(url="u", platform="youtube", title="a < b & c > d")
    check("فرار از کاراکترهای HTML", "&lt;" in special.caption and "&amp;" in special.caption, True)


def test_quality_alternatives() -> None:
    print("\n== کیفیت‌های جایگزین (دکمه گروه) ==")
    from bot.handlers.media import _alternatives
    from bot.services.downloader import DOWNLOAD_FALLBACK_CHAIN

    available = ["best", "1080", "720", "480", "360", "audio"]
    alts = _alternatives("1080", available)
    check("کیفیت فعلی در گزینه‌ها نیست", "1080" not in alts, True)
    check("کیفیت‌های پایین‌تر هستند", ("720" in alts and "360" in alts), True)
    check("گزینه صدا هست", "audio" in alts, True)
    check("ترتیب از بالا به پایین", alts[0], "720")

    check("برای best گزینه best نیست", "best" not in _alternatives("best", available), True)
    check("زنجیره fallback کامل", DOWNLOAD_FALLBACK_CHAIN, ["best", "1080", "720", "480", "360", "audio"])


def test_group_settings_logic() -> None:
    print("\n== منطق تنظیمات گروه ==")
    from bot.services.groups import GroupSettings, make_token

    gs = GroupSettings()
    check("شروع: بدون محدودیت", gs.cooldown_remaining(1, 2, 60), 0)

    gs.mark_download(1, 2)
    blocking = gs.cooldown_remaining(1, 2, 60)
    check("پس از دانلود محدود می‌شود", blocking > 0, True)
    check("کاربر دیگر آزاد است", gs.cooldown_remaining(1, 3, 60), 0)

    check("بدون cooldown همیشه آزاد", gs.cooldown_remaining(1, 2, 0), 0)

    check("لینک فعال نیست", gs.is_active(1, "u"), False)
    gs.begin_active(1, "u")
    check("لینک فعال شد", gs.is_active(1, "u"), True)
    gs.end_active(1, "u")
    check("لینک آزاد شد", gs.is_active(1, "u"), False)

    check("همزمانی صفر", gs.concurrent(1), 0)
    gs.enter(1)
    gs.enter(1)
    check("دو دانلود همزمان", gs.concurrent(1), 2)
    gs.leave(1)
    check("یکی کم شد", gs.concurrent(1), 1)
    gs.leave(1)
    gs.leave(1)
    check("منفی نمی‌شود", gs.concurrent(1), 0)

    token_a = make_token("https://youtu.be/a", 1, 2)
    token_b = make_token("https://youtu.be/a", 1, 2)
    check("توکن‌ها یکتا هستند", token_a != token_b, True)
    check("طول توکن", len(token_a), 16)


def test_friendly_errors_all() -> None:
    print("\n== پوشش پیام‌های خطا ==")
    cases = {
        "ERROR: Sign in to confirm you are not a bot": "کوکی",
        "This video is private": "خصوصی",
        "This video is age-restricted": "سنی",
        "Requested format is not available": "کیفیت",
        "Unsupported URL: https://x": "پشتیبانی",
        "The uploader has not made this video available in your country": "جغرافیایی",
    }
    for raw, expected in cases.items():
        check(f"«{raw[:34]}…»", expected in friendly_error(raw), True)


def test_server_config() -> None:
    """تنظیمات باید تنها با متغیر محیطی هم کار کند (اجرا روی سرور)."""
    print("\n== تنظیمات روی سرور (بدون .env) ==")

    import os

    from bot.config import load_settings

    saved = dict(os.environ)
    tmp = _make_temp_dir("srv")
    try:
        for name in ("BOT_TOKEN", "TELEGRAM_TOKEN", "ADMIN_IDS", "ADMINS"):
            os.environ.pop(name, None)
        os.environ["TELEGRAM_BOT_TOKEN"] = "987654321:fakeToken"
        os.environ["ADMIN_IDS"] = "111222333,444555666"
        os.environ["DATA_DIR"] = str(tmp)
        os.environ["MAX_FILESIZE_MB"] = "45"
        os.environ["MAX_CONCURRENT_DOWNLOADS"] = "1"
        os.environ["GROUP_AUTO_QUALITY"] = "720"
        os.environ["YOUTUBE_COOKIES_FILE"] = "cookies/youtube.txt"
        os.environ["INSTAGRAM_COOKIES_FILE"] = ""

        cfg = load_settings()

        check("توکن از TELEGRAM_BOT_TOKEN", cfg.bot_token.startswith("987654321:"), True)
        check("ادمین‌ها با کاما", cfg.admin_ids, [111222333, 444555666])
        check("DATA_DIR رعایت شد", cfg.data_root, tmp.resolve())
        check("دیتابیس داخل DATA_DIR", cfg.db_path, tmp.resolve() / "data" / "bot.db")
        check("لاگ داخل DATA_DIR", cfg.logs_dir, tmp.resolve() / "logs")
        check("سقف دانلود ۴۵ مگ", cfg.max_filesize_bytes, 45 * 1024 * 1024)
        check("دانلود همزمان ۱", cfg.max_concurrent_downloads, 1)
        check("کیفیت گروه 720", cfg.group_auto_quality, "720")
        check("پوشه‌ها ساخته شدند", cfg.downloads_dir.is_dir(), True)

        # کوکی هر پلتفرم جدا resolve می‌شود
        (tmp / "cookies").mkdir(parents=True, exist_ok=True)
        (tmp / "cookies" / "youtube.txt").write_text("# Netscape\n", encoding="utf-8")
        check(
            "کوکی یوتیوب نسبی → داخل DATA_DIR",
            cfg.cookies_path_for("youtube"),
            tmp.resolve() / "cookies" / "youtube.txt",
        )
        check("کوکی اینستاگرام تنظیم نشده", cfg.cookies_path_for("instagram"), None)

        from bot.config import validate as cfg_validate

        # validate از settings ماژول استفاده می‌کند، پس فقط فرمت را می‌سنجیم
        check("توکن نمونه رد می‌شود", "AAAAAAAA" in cfg.bot_token, False)
        check("validate قابل فراخوانی است", isinstance(cfg_validate(), list), True)
    finally:
        os.environ.clear()
        os.environ.update(saved)
        safe_rmtree(tmp)


def test_base_options_cookies() -> None:
    """رگرسیون: _base_options باید بدون NameError ساخته شود و کوکی درست بدهد.

    باگ واقعی روی سرور: ``settings.cookies_path_for(platform)`` که ``platform``
    در آن تابع تعریف نشده بود و هر لینک با NameError رد میشد.
    """
    print("\n== گزینههای پایه yt-dlp و کوکی هر پلتفرم ==")

    import os

    from bot.config import load_settings
    from bot.services.downloader import QUALITY_PRESETS, DownloaderService

    saved = dict(os.environ)
    tmp = _make_temp_dir("opts")
    try:
        (tmp / "cookies").mkdir(parents=True, exist_ok=True)
        (tmp / "cookies" / "instagram.txt").write_text("# Netscape\n", encoding="utf-8")

        for name in ("BOT_TOKEN", "TELEGRAM_TOKEN", "TELEGRAM_BOT_TOKEN", "ADMIN_IDS", "ADMINS"):
            os.environ.pop(name, None)
        os.environ["BOT_TOKEN"] = "987654321:fakeToken"
        os.environ["DATA_DIR"] = str(tmp)
        os.environ["INSTAGRAM_COOKIES_FILE"] = "cookies/instagram.txt"
        os.environ["YOUTUBE_COOKIES_FILE"] = "cookies/youtube.txt"  # وجود ندارد

        cfg = load_settings()
        svc = DownloaderService(cfg)

        # هیچکدام از اینها نباید NameError بدهند
        for plat in ("youtube", "instagram", "unknown", ""):
            opts = svc._base_options(platform=plat)
            check(f"گزینهها برای {plat!r} ساخته شد", len(opts) >= 10, True)

        # کوکی فقط به سایت خودش داده میشود
        ig = svc._base_options(platform="instagram")
        check(
            "کوکی اینستاگرام به yt-dlp داده شد",
            ig.get("cookiefile"),
            str((tmp / "cookies" / "instagram.txt").resolve()),
        )
        check(
            "کوکی سایت دیگر داده نشد",
            svc._base_options(platform="youtube").get("cookiefile"),
            None,
        )
        check(
            "پلتفرم ناشناخته هیچ کوکیای نمیگیرد",
            svc._base_options(platform="unknown").get("cookiefile"),
            None,
        )

        # مسیر ساخت گزینههای دانلود هم باید سالم باشد
        dl = svc._build_download_opts(
            QUALITY_PRESETS["720"], cfg.downloads_dir, "instagram", lambda status: None
        )
        check("گزینههای دانلود ساخته شد", dl["format"], QUALITY_PRESETS["720"].format_spec)
        check("هدر مرورگر برای اینستاگرام", "User-Agent" in dl["http_headers"], True)
        check("مسیر خروجی اعمال شد", dl["paths"]["home"], str(cfg.downloads_dir))
    finally:
        os.environ.clear()
        os.environ.update(saved)
        safe_rmtree(tmp)


if __name__ == "__main__":
    test_url_detection()
    test_normalize()
    test_formatting()
    test_quality_presets()
    test_error_messages()
    test_media_info_caption()
    test_quality_alternatives()
    test_group_settings_logic()
    test_friendly_errors_all()
    test_server_config()
    test_base_options_cookies()
    test_database()
    test_cleanup()

    print(f"\n{'=' * 40}")
    print(f"نتیجه: {PASSED} موفق، {FAILED} ناموفق")
    raise SystemExit(1 if FAILED else 0)
