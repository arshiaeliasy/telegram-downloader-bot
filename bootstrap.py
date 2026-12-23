"""بوت‌استرپ کامل پروژه: ساخت venv، نصب pip و نصب وابستگی‌ها.

این اسکریپت محدودیت‌های محیط‌هایی را دور می‌زند که در آن‌ها ``python -m venv``
هنگام نصب pip شکست می‌خورد (مثلاً وقتی پوشه Temp سیستم قابل نوشتن نیست).

استفاده:
    python bootstrap.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent
VENV = PROJECT / "venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = PROJECT / "requirements.txt"


def log(msg: str) -> None:
    print(msg, flush=True)


def run(cmd: list[str], **kwargs) -> int:
    log("    $ " + " ".join(cmd))
    return subprocess.call(cmd, **kwargs)


def create_venv() -> bool:
    """ساخت venv بدون pip (سپس pip را دستی می‌گذاریم)."""
    if PYTHON.exists():
        log(f"[1] محیط مجازی از قبل موجود است: {VENV}")
        return True

    log("[1] ساخت محیط مجازی...")
    code = run([sys.executable, "-m", "venv", "--without-pip", str(VENV)])
    if code != 0 or not PYTHON.exists():
        log("    ساخت venv ناموفق بود.")
        return False
    return True


def _bundled_pip_wheels() -> list[Path]:
    """فایل‌های wheel همراه نصب پایتون."""
    candidates: list[Path] = []
    for key in ("stdlib", "purelib", "platlib"):
        base = sysconfig.get_paths().get(key)
        if base:
            candidates.append(Path(base) / "ensurepip" / "_bundled")
    candidates.append(Path(sys.base_prefix) / "Lib" / "ensurepip" / "_bundled")

    wheels: list[Path] = []
    for folder in candidates:
        if folder.is_dir():
            wheels.extend(sorted(folder.glob("pip-*.whl")))
    return wheels


def install_pip_in_venv() -> bool:
    """نصب pip داخل venv با استخراج مستقیم wheel (بدون نیاز به temp)."""
    probe = subprocess.run(
        [str(PYTHON), "-m", "pip", "--version"],
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        log(f"[2] pip از قبل نصب است: {probe.stdout.strip()}")
        return True

    log("[2] نصب pip داخل محیط مجازی...")
    wheels = _bundled_pip_wheels()
    if not wheels:
        log("    فایل wheel مربوط به pip پیدا نشد.")
        log("    راه‌حل جایگزین:  python -m ensurepip --default-pip")
        return False

    wheel = wheels[-1]
    site = VENV / ("Lib/site-packages" if os.name == "nt" else f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")
    site.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(wheel) as zf:
            zf.extractall(site)
    except (OSError, zipfile.BadZipFile) as exc:
        log(f"    استخراج ناموفق: {exc}")
        return False

    probe = subprocess.run(
        [str(PYTHON), "-m", "pip", "--version"], capture_output=True, text=True
    )
    if probe.returncode != 0:
        log("    pip پس از استخراج هم کار نکرد.")
        return False
    log(f"    {probe.stdout.strip()}")
    return True


def install_dependencies() -> bool:
    """نصب وابستگی‌ها با wrapper مخصوص پوشه موقت."""
    log("[3] نصب وابستگی‌ها...")
    wrapper = PROJECT / "run_pip.py"
    if wrapper.exists():
        code = run([str(PYTHON), str(wrapper), "install", "--no-input", "-r", str(REQUIREMENTS)])
    else:
        code = run([str(PYTHON), "-m", "pip", "install", "--no-input", "-r", str(REQUIREMENTS)])
    return code == 0


def ensure_env_file() -> None:
    env = PROJECT / ".env"
    example = PROJECT / ".env.example"
    if not env.exists() and example.exists():
        env.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        log("[4] فایل .env از .env.example ساخته شد (توکن را در آن وارد کنید).")
    else:
        log("[4] فایل .env موجود است.")


def main() -> int:
    log("=" * 60)
    log("  نصب ربات دانلودر تلگرام")
    log("=" * 60)

    if not create_venv():
        return 1
    if not install_pip_in_venv():
        return 1
    if not install_dependencies():
        log("\n❌ نصب وابستگی‌ها ناموفق بود.")
        return 1
    ensure_env_file()

    log("")
    log("=" * 60)
    log("  ✅ نصب کامل شد")
    log("=" * 60)
    log("  گام بعدی:")
    log("    1) توکن ربات را در فایل .env بگذارید")
    log("    2) python check_setup.py   ← بررسی سلامت")
    log("    3) python main.py          ← اجرای ربات")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
