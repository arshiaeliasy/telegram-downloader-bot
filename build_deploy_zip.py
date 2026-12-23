"""ساخت آرشیو استقرار برای FadeHost (نامهای استاندارد لینوکسی با «/»)."""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "telegram-bot-fadehost.zip"

INCLUDE_FILES = [
    "main.py",
    "requirements.txt",
    "check_setup.py",
    "README.md",
    "DEPLOY-FADEHOST.md",
    ".env.example",
    ".env.fadehost",
    ".gitignore",
]
INCLUDE_DIRS = ["bot"]
SKIP_PARTS = {"__pycache__", ".pytest_cache"}
SKIP_SUFFIX = {".pyc", ".pyo"}


def main() -> int:
    entries: list[Path] = []
    for name in INCLUDE_FILES:
        path = ROOT / name
        if path.is_file():
            entries.append(path)
        else:
            print(f"  [!] پیدا نشد: {name}")

    for name in INCLUDE_DIRS:
        for path in sorted((ROOT / name).rglob("*")):
            if path.is_file():
                entries.append(path)

    kept = [
        p
        for p in entries
        if not (SKIP_PARTS & set(p.parts)) and p.suffix not in SKIP_SUFFIX
    ]

    if OUT.exists():
        OUT.unlink()

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(kept):
            rel = path.relative_to(ROOT).as_posix()
            archive.write(path, rel)

    # بررسی سلامت آرشیو
    with zipfile.ZipFile(OUT) as archive:
        bad = archive.testzip()
        names = archive.namelist()
        backslashes = [n for n in names if "\\" in n]
        has_env = any(n == ".env" or n.startswith(".env/") for n in names)
        has_venv = any(n.startswith("venv/") or n.startswith("tools/") for n in names)

    print(f"ساخته شد: {OUT}")
    print(f"  فایل: {len(names)}   حجم: {OUT.stat().st_size / 1024:.1f} کیلوبایت")
    print(f"  سالم: {bad is None}   بکاسلش: {len(backslashes)}")
    print(f"  .env لو رفته: {has_env}   venv/tools داخل آرشیو: {has_venv}")
    return 1 if (bad or backslashes or has_env or has_venv) else 0


if __name__ == "__main__":
    raise SystemExit(main())
