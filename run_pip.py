"""اجرای pip با پوشه موقت جایگزین.

مشکل: در این محیط، ``tempfile.mkdtemp`` پوشه‌ای می‌سازد که بلافاصله
غیرقابل خواندن/نوشتن است، بنابراین pip هنگام باز کردن بسته‌ها شکست می‌خورد.
راه‌حل: ساخت پوشه موقت با ``os.makedirs`` و جایگزینی ``mkdtemp``.

استفاده:
    python run_pip.py install -r requirements.txt
"""

from __future__ import annotations

import os
import runpy
import sys
import tempfile
import uuid
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
TMP_ROOT = PROJECT / ".pip-tmp"

TMP_ROOT.mkdir(parents=True, exist_ok=True)

os.environ["TEMP"] = str(TMP_ROOT)
os.environ["TMP"] = str(TMP_ROOT)
os.environ["TMPDIR"] = str(TMP_ROOT)
tempfile.tempdir = str(TMP_ROOT)

_ORIGINAL_MKDTEMP = tempfile.mkdtemp


def _safe_mkdtemp(suffix: str | None = None, prefix: str | None = None, dir: str | None = None):
    """نسخه‌ای از mkdtemp که پوشه را با os.makedirs می‌سازد."""
    base = Path(dir or tempfile.gettempdir())
    for _ in range(100):
        name = f"{prefix or 'tmp'}{uuid.uuid4().hex[:8]}{suffix or ''}"
        candidate = base / name
        try:
            os.makedirs(candidate)
        except FileExistsError:
            continue
        return str(candidate)
    return _ORIGINAL_MKDTEMP(suffix=suffix, prefix=prefix, dir=dir)


tempfile.mkdtemp = _safe_mkdtemp  # type: ignore[assignment]

print(f"[run_pip] tempdir -> {tempfile.gettempdir()}", file=sys.stderr)

sys.argv = ["pip"] + sys.argv[1:]
runpy.run_module("pip", run_name="__main__", alter_sys=True)
