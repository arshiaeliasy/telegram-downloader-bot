"""تست یکپارچه: استخراج اطلاعات و دانلود واقعی (نیازمند اینترنت)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from bot.services.downloader import downloader  # noqa: E402
from bot.utils import safe_rmtree  # noqa: E402

# آرگومان‌های خط فرمان (به‌جز فلگ‌ها مثل --network) به‌عنوان URL در نظر گرفته می‌شوند
ARGS = [a for a in sys.argv[1:] if not a.startswith("-")]
URL = ARGS[0] if ARGS else "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
WORK = PROJECT / ".test-tmp" / "integration"


async def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)

    print(f"[1] استخراج اطلاعات: {URL}")
    try:
        info = await downloader.extract_info(URL)
    except Exception as exc:  # noqa: BLE001
        print(f"    FAILED: {type(exc).__name__}: {exc}")
        return 1

    print(f"    عنوان    : {info.title}")
    print(f"    سازنده   : {info.uploader}")
    print(f"    مدت      : {info.duration}s")
    print(f"    پلتفرم   : {info.platform}")
    keys = downloader.available_quality_keys(info)
    print(f"    کیفیت‌ها : {keys}")

    print("\n[2] دانلود با کیفیت 360p")
    last = {"pct": -1}

    def on_progress(status: dict) -> None:
        total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        done = status.get("downloaded_bytes") or 0
        if total:
            pct = int(done / total * 100)
            if pct >= last["pct"] + 25:
                last["pct"] = pct
                print(f"    پیشرفت: {pct}%")

    result = await downloader.download(URL, "360", WORK, progress_cb=on_progress)
    if not result.ok:
        print(f"    FAILED: {result.error}")
        return 1

    print(f"    موفق: {len(result.files)} فایل، حجم کل {result.size} بایت")
    for f in result.files:
        print(f"      • {f.name} ({f.stat().st_size} بایت)")

    print("\n[3] پاک‌سازی")
    safe_rmtree(WORK)
    print("    انجام شد")
    print("\n✅ تست یکپارچه موفق بود")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
