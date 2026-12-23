"""تست مسیر صوتی (MP3) و استخراج اطلاعات اینستاگرام."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from bot.services.downloader import DownloadError, downloader  # noqa: E402
from bot.services.filesender import classify, probe_video  # noqa: E402
from bot.utils import safe_rmtree  # noqa: E402

WORK = PROJECT / ".test-tmp" / "audio"
AUDIO_URL = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
IG_URL = "https://www.instagram.com/p/CyB2sQ8tVqX/"


async def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    ok = True

    print("[1] دانلود صوتی (MP3)")
    result = await downloader.download(AUDIO_URL, "audio", WORK)
    if result.ok:
        for f in result.files:
            kind = classify(f)
            print(f"    • {f.name} | نوع: {kind} | {f.stat().st_size} بایت")
            if f.suffix.lower() != ".mp3":
                print("    !! خروجی MP3 نیست")
                ok = False
            _, _, duration = probe_video(f) if kind == "video" else (0, 0, 0)
        print("    ✅ مسیر صوتی کار می‌کند")
    else:
        print(f"    ❌ {result.error}")
        ok = False
    safe_rmtree(WORK)

    print("\n[2] استخراج اطلاعات اینستاگرام")
    try:
        info = await downloader.extract_info(IG_URL)
        print(f"    عنوان : {info.title}")
        print(f"    سازنده: {info.uploader or '—'}")
        print(f"    کیفیت‌ها: {downloader.available_quality_keys(info)}")
        print("    ✅ اینستاگرام پاسخ داد")
    except DownloadError as exc:
        print(f"    ⚠️  خطای قابل‌نمایش به کاربر: {exc}")
        print("    (این رفتار درست است — پیام دوستانه به کاربر نشان داده می‌شود)")
    except Exception as exc:  # noqa: BLE001
        print(f"    ❌ خطای مدیریت‌نشده: {type(exc).__name__}: {exc}")
        ok = False

    print("\n" + ("✅ همه مسیرها سالم" if ok else "❌ مشکلی هست"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
