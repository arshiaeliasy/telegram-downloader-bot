"""اجرای همه تست‌ها به ترتیب.

استفاده:
    python tests/run_all.py            # فقط تست‌های آفلاین/سریع
    python tests/run_all.py --network  # + تست‌های واقعی دانلود
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TESTS_DIR = Path(__file__).resolve().parent

# تست‌های همیشه اجرا می‌شوند (بدون نیاز به اینترنت)
OFFLINE_SUITES = [
    ("تست‌های واحد", "test_units.py"),
    ("راه‌اندازی و ثبت هندلرها", "test_startup.py"),
    ("رفتار ربات در گروه", "test_group_flow.py"),
    ("کیفیت گروه و محافظ حجم", "test_group_download_best.py"),
]

# تست‌هایی که به اینترنت و دانلود واقعی نیاز دارند
NETWORK_SUITES = [
    ("استخراج اطلاعات اینستاگرام", "test_audio_and_instagram.py"),
    ("دانلود واقعی یوتیوب", "test_integration.py"),
]


def main() -> int:
    want_network = "--network" in sys.argv

    suites = list(OFFLINE_SUITES)
    if want_network:
        suites += NETWORK_SUITES

    passed = 0
    failed: list[str] = []

    for label, filename in suites:
        path = TESTS_DIR / filename
        print("\n" + "=" * 60)
        print(f"  {label}  ({filename})")
        print("=" * 60)
        command = [sys.executable, str(path)]
        if want_network:
            command.append("--network")
        code = subprocess.call(command)
        if code == 0:
            passed += 1
        else:
            failed.append(f"{label} ({filename})")

    if not want_network:
        print(
            "\n  ℹ️  تست‌های دانلود واقعی اجرا نشدند. "
            "برای اجرای آن‌ها: python tests/run_all.py --network"
        )

    print("\n" + "=" * 60)
    print(f"  نتیجه نهایی: {passed} از {len(suites)} مجموعه موفق")
    if failed:
        print("  ناموفق:")
        for name in failed:
            print(f"    • {name}")
    print("=" * 60)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
