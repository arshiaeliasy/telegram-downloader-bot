"""تست مسیر کیفیت «best» و محافظت از دانلود فایل‌های غول‌آسا.

این همان مسیری است که وقتی کسی لینک را در گروه پیست می‌کند اجرا می‌شود.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from bot.config import settings  # noqa: E402
from bot.handlers.media import _alternatives  # noqa: E402
from bot.services import downloader as dl  # noqa: E402
from bot.services.downloader import (  # noqa: E402
    TOO_LARGE_MESSAGE,
    downloader,
    estimate_size,
    friendly_error,
)
from bot.utils import human_size, safe_rmtree  # noqa: E402

BIG_4K = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
WORK = PROJECT / ".test-tmp" / "best"

PASSED = 0
FAILED = 0


def check(label: str, actual, expected) -> None:
    global PASSED, FAILED
    if actual == expected:
        PASSED += 1
        print(f"  [OK]   {label}")
    else:
        FAILED += 1
        print(f"  [FAIL] {label}\n         انتظار: {expected!r}\n         نتیجه : {actual!r}")


def test_estimate_size() -> None:
    print("\n== ۱) تخمین حجم ==")
    check("فایل مشخص", estimate_size({"filesize": 1234}), 1234)
    check("حجم تقریبی", estimate_size({"filesize_approx": 555}), 555)
    check(
        "مجموع ویدئو + صدا",
        estimate_size({"requested_formats": [{"filesize": 100}, {"filesize": 50}]}),
        150,
    )
    check("با بیت‌ریت و مدت", estimate_size({"duration": 8, "tbr": 1000}), 1000000)
    check("ناشناخته", estimate_size({}), 0)
    check("خالی", estimate_size(None), 0)


def test_size_guard_logic() -> None:
    print("\n== ۲) منطق سقف حجم ==")
    # سقف خودکار = ۴ برابر سقف ارسال
    original = settings.max_filesize_mb
    try:
        object.__setattr__(settings, "max_filesize_mb", 0)
        check("سقف خودکار", settings.max_filesize_bytes, settings.max_upload_bytes * 4)
        object.__setattr__(settings, "max_filesize_mb", 123)
        check("سقف دستی", settings.max_filesize_bytes, 123 * 1024 * 1024)
    finally:
        object.__setattr__(settings, "max_filesize_mb", original)


def test_alternatives() -> None:
    print("\n== ۳) گزینه‌های دکمه کیفیت ==")
    available = ["best", "1080", "720", "480", "360", "audio"]
    check("بعد از best اول 1080", _alternatives("best", available)[0], "1080")
    check("صدا آخرین گزینه", _alternatives("best", available)[-1], "audio")
    check("برای 360 فقط صدا", _alternatives("360", available), ["audio"])
    check("برای audio چیزی نیست", _alternatives("audio", available), [])


async def test_large_aborts_fast() -> None:
    print("\n== ۴) ویدئوی ۴K با سقف کوچک: باید سریع رد شود ==")
    original = settings.max_filesize_mb
    object.__setattr__(settings, "max_filesize_mb", 3)  # سقف ۳ مگابایت
    try:
        limit = settings.max_filesize_bytes
        print(f"    سقف آزمایشی: {human_size(limit)}")
        work = WORK / "abort"
        safe_rmtree(work)
        start = time.monotonic()
        result = await downloader.download(BIG_4K, "best", work)
        elapsed = time.monotonic() - start
        print(f"    نتیجه : ok={result.ok} error={result.error[:60]!r}")
        print(f"    زمان  : {elapsed:.1f} ثانیه")

        check("دانلود انجام نشد", result.ok, False)
        check("پیام «بزرگ‌تر از سقف»", result.error, TOO_LARGE_MESSAGE)
        check("سریع رد شد (< ۹۰ ثانیه)", elapsed < 90, True)
        check("فایلی دانلود نشد", list(work.rglob("*")) if work.exists() else [], [])
        safe_rmtree(work)
    finally:
        object.__setattr__(settings, "max_filesize_mb", original)


async def test_small_download() -> None:
    print("\n== ۵) دانلود واقعی (کیفیت ۳۶۰p) ==")
    print(f"    سقف: {human_size(settings.max_filesize_bytes)}")
    work = WORK / "small"
    safe_rmtree(work)
    start = time.monotonic()
    result = await downloader.download(BIG_4K, "360", work)
    elapsed = time.monotonic() - start

    if not result.ok:
        check(f"دانلود موفق ({result.error})", False, True)
        return

    print(f"    حجم  : {human_size(result.size)} در {elapsed:.1f} ثانیه")
    for f in result.files:
        print(f"      • {f.name}")
    check("فایل ساخته شد", len(result.files) > 0, True)
    check("حجم معقول", 0 < result.size < settings.max_filesize_bytes, True)
    check("فایل روی دیسک هست", all(f.exists() for f in result.files), True)
    safe_rmtree(work)


async def test_size_aware_selection() -> None:
    """انتخاب فرمت باید سقف حجم را رعایت کند (قطعی، بدون دانلود)."""
    print("\n== ۶) انتخاب فرمت با توجه به سقف حجم ==")
    info = await downloader.extract_info(BIG_4K)
    available = downloader.available_quality_keys(info)
    check("کیفیت‌ها شناسایی شدند", "1080" in available and "360" in available, True)

    from bot.services.downloader import QUALITY_PRESETS

    platform = "youtube"

    # سقف بزرگ: باید بزرگ‌ترین فرمت انتخاب شود
    big = settings.max_upload_bytes * 4
    sel_big, _ = downloader._select_format_sync(
        BIG_4K, QUALITY_PRESETS["1080"], platform, max_bytes=big
    )
    check("با سقف بزرگ ۱۰۸۰ انتخاب شد", sel_big.ok, True)
    print(f"    1080 / سقف {human_size(big)} → {sel_big.format_id} ({human_size(sel_big.estimated)})")

    # سقف کوچک: هر چه انتخاب می‌شود باید زیر سقف باشد
    small = 12 * 1024 * 1024
    sel_small, _ = downloader._select_format_sync(
        BIG_4K, QUALITY_PRESETS["1080"], platform, max_bytes=small
    )
    print(f"    1080 / سقف {human_size(small)} → {sel_small.format_id} ({human_size(sel_small.estimated)})")
    if sel_small.ok:
        check("انتخاب زیر سقف ماند", sel_small.estimated <= small, True)
    else:
        check("یا صریحاً رد شد", sel_small.error, TOO_LARGE_MESSAGE)

    # سقف بسیار کوچک: باید رد شود
    tiny = 512 * 1024
    sel_tiny, _ = downloader._select_format_sync(
        BIG_4K, QUALITY_PRESETS["best"], platform, max_bytes=tiny
    )
    check("با سقف ۵۱۲KB رد شد", sel_tiny.error, TOO_LARGE_MESSAGE)
    check("واحد اندازه گزارش شد", sel_tiny.estimated > tiny, True)


async def main() -> int:
    want_network = "--network" in sys.argv
    WORK.mkdir(parents=True, exist_ok=True)
    print("=" * 58)
    print("  تست مسیر گروه: کیفیت best و محافظ حجم")
    print("=" * 58)

    test_estimate_size()
    test_size_guard_logic()
    test_alternatives()

    if not want_network:
        print("\n  ℹ️  تست‌های شبکه رد شدند. برای اجرا: --network")
    else:
        await test_large_aborts_fast()
        await test_small_download()
        await test_size_aware_selection()

    print("\n" + "=" * 58)
    print(f"  نتیجه: {PASSED} موفق، {FAILED} ناموفق")
    print("=" * 58)
    safe_rmtree(WORK.parent)
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
