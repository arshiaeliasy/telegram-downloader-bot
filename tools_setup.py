"""دانلود نسخه قابل‌حمل ffmpeg/ffprobe داخل پوشه tools پروژه.

استفاده:
    python tools_setup.py

روی لینوکس اگر ffmpeg سیستمی نصب باشد (apt install ffmpeg) نیازی به این
اسکریپت نیست و همان استفاده می‌شود. روی هاست‌های بدون apt، بسته
`imageio-ffmpeg` (در requirements.txt) خودش ffmpeg را فراهم می‌کند.
"""

from __future__ import annotations

import io
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent
TOOLS = PROJECT / "tools"
TMP = PROJECT / ".pip-tmp"

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
MACHINE = platform.machine().lower()
IS_ARM = MACHINE in {"aarch64", "arm64", "armv8l", "armv7l"}

WANTED = ("ffmpeg.exe", "ffprobe.exe") if IS_WINDOWS else ("ffmpeg", "ffprobe")

BTBN = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"

SOURCES: list[tuple[str, str, str]] = []
if IS_WINDOWS:
    SOURCES += [
        ("BtbN win64", BTBN + "ffmpeg-master-latest-win64-gpl.zip", "zip"),
        ("gyan.dev", "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip", "zip"),
    ]
elif IS_MAC:
    SOURCES += [
        ("evermeet ffmpeg", "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip", "zip"),
        ("evermeet ffprobe", "https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip", "zip"),
    ]
else:  # لینوکس
    arch = "linuxarm64" if IS_ARM else "linux64"
    SOURCES += [
        ("BtbN " + arch, BTBN + f"ffmpeg-master-latest-{arch}-gpl.tar.xz", "tar"),
        (
            "johnvansickle static",
            (
                "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz"
                if IS_ARM
                else "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
            ),
            "tar",
        ),
    ]


def system_ffmpeg() -> str | None:
    """ffmpeg نصب‌شده روی سیستم (apt/brew)."""
    return shutil.which("ffmpeg")


def in_tools() -> str | None:
    for name in WANTED:
        path = TOOLS / name
        if path.is_file():
            return str(path)
    return None


def already_installed() -> bool:
    return all((TOOLS / name).exists() for name in WANTED)


def download(url: str, dest: Path) -> None:
    print(f"    دریافت از {url.split('/')[2]} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:  # noqa: S310
        total = int(resp.headers.get("Content-Length") or 0)
        read = 0
        with dest.open("wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk)
                read += len(chunk)
                if total:
                    pct = read / total * 100
                    print(f"\r    {pct:5.1f}%  ({read // 1048576}MB)", end="", flush=True)
    print()


def extract(archive: Path, kind: str) -> bool:
    print("    استخراج فایل‌ها...")
    TOOLS.mkdir(parents=True, exist_ok=True)
    found: dict[str, bytes] = {}

    if kind == "zip" or archive.suffix == ".zip":
        try:
            with zipfile.ZipFile(archive) as zf:
                for member in zf.namelist():
                    name = Path(member).name.lower()
                    if name in WANTED and name not in found:
                        found[name] = zf.read(member)
                        print(f"      + {member}")
        except zipfile.BadZipFile:
            print("    فایل دانلودشده معتبر نیست.")
            return False
    else:
        try:
            with tarfile.open(archive, "r:*") as tf:
                for member in tf.getmembers():
                    if not member.isfile():
                        continue
                    name = Path(member.name).name.lower()
                    if name in WANTED and name not in found:
                        handle = tf.extractfile(member)
                        if handle is None:
                            continue
                        found[name] = handle.read()
                        print(f"      + {member.name}")
        except (tarfile.TarError, OSError) as exc:
            print(f"    استخراج ناموفق: {exc}")
            return False

    if not found:
        print("    هیچ‌کدام از ffmpeg/ffprobe پیدا نشد.")
        return False

    # ممکن است یک آرشیو فقط ffmpeg داشته باشد (mac)
    for name, data in found.items():
        target = TOOLS / name
        target.write_bytes(data)
        if not IS_WINDOWS:
            target.chmod(0o755)
    return all((TOOLS / name).exists() for name in WANTED)


def verify() -> bool:
    print("    بررسی اجرای ffmpeg...")
    binary = TOOLS / WANTED[0]
    try:
        out = subprocess.run(
            [str(binary), "-version"],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"    اجرا ناموفق: {exc}")
        return False
    print("    " + out.stdout.splitlines()[0])
    return True


def main() -> int:
    print("=" * 60)
    print("  نصب ffmpeg قابل‌حمل")
    print("=" * 60)
    print(f"  سیستم: {sys.platform} / {MACHINE}")

    if already_installed() and verify():
        print("\n✅ ffmpeg از قبل در tools نصب است.")
        return 0

    found = in_tools()
    if not found and not IS_WINDOWS:
        system = system_ffmpeg()
        if system:
            print(f"\n✅ ffmpeg سیستم استفاده می‌شود: {system}")
            print("   نیازی به نسخه قابل‌حمل نیست.")
            return 0
        print("\n  نسخه سیستمی پیدا نشد؛ نسخه قابل‌حمل دانلود می‌شود...")

    TMP.mkdir(parents=True, exist_ok=True)
    archive = TMP / ("ffmpeg.tar.xz" if not IS_WINDOWS and not IS_MAC else "ffmpeg.zip")

    if IS_MAC:
        # evermeet دو فایل جدا می‌دهد
        ok = True
        for label, url in (
            ("ffmpeg", "https://evermeet.cx/ffmpeg/getrelease/ffmpeg/zip"),
            ("ffprobe", "https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip"),
        ):
            print(f"\n[منبع] {label}")
            try:
                download(url, archive)
            except Exception as exc:  # noqa: BLE001
                print(f"    دانلود ناموفق: {type(exc).__name__}: {exc}")
                ok = False
                continue
            TOOLS.mkdir(parents=True, exist_ok=True)
            try:
                with zipfile.ZipFile(archive) as zf:
                    for member in zf.namelist():
                        if Path(member).name == label:
                            (TOOLS / label).write_bytes(zf.read(member))
                            (TOOLS / label).chmod(0o755)
                            print(f"      + {label}")
            except zipfile.BadZipFile:
                print("    فایل معتبر نیست.")
                ok = False
        archive.unlink(missing_ok=True)
        if ok and verify():
            print(f"\n✅ ffmpeg در {TOOLS} نصب شد.")
            return 0
        print("\n❌ نصب خودکار ناموفق بود. دستی نصب کنید:  brew install ffmpeg")
        return 1

    for label, url, kind in SOURCES:
        print(f"\n[منبع] {label}")
        try:
            download(url, archive)
        except Exception as exc:  # noqa: BLE001
            print(f"    دانلود ناموفق: {type(exc).__name__}: {exc}")
            continue

        if extract(archive, kind) and verify():
            archive.unlink(missing_ok=True)
            print(f"\n✅ ffmpeg در {TOOLS} نصب شد.")
            return 0
        print("    این منبع کار نکرد؛ منبع بعدی امتحان می‌شود.")

    archive.unlink(missing_ok=True)
    print("\n❌ نصب خودکار ناموفق بود.")
    if IS_WINDOWS:
        print("   دستی نصب کنید:  winget install Gyan.FFmpeg")
    else:
        print("   دستی نصب کنید:  sudo apt install -y ffmpeg")
        print("   یا:  pip install imageio-ffmpeg")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())