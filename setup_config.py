"""ویزارد تنظیم اولیه: توکن ربات و آیدی ادمین را می‌گیرد و در .env می‌نویسد.

اجرا:
    setup_config.bat            (ویندوز — دوبار کلیک)
    venv\\Scripts\\python.exe setup_config.py
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent
ENV_PATH = PROJECT / ".env"
EXAMPLE_PATH = PROJECT / ".env.example"

TOKEN_RE = re.compile(r"^\d{6,}:[A-Za-z0-9_-]{30,}$")


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nلغو شد.")
        raise SystemExit(1)


def verify_token(token: str) -> tuple[bool, str]:
    """توکن را با getMe در تلگرام بررسی می‌کند."""
    url = f"https://api.telegram.org/bot{token}/getMe"
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return False, "توکن نامعتبر است (تلگرام آن را قبول نکرد)."
        return False, f"پاسخ غیرمنتظره از تلگرام (کد {exc.code})."
    except urllib.error.URLError as exc:
        return True, f"اتصال به تلگرام برقرار نشد ({exc.reason}) — ولی فرمت توکن درست است."
    except Exception as exc:  # noqa: BLE001
        return True, f"بررسی آنلاین ممکن نشد ({exc}) — فرمت توکن درست است."

    if not payload.get("ok"):
        return False, f"توکن نامعتبر است: {payload.get('description', 'دلیل نامشخص')}"

    me = payload.get("result", {})
    name = me.get("first_name", "")
    username = me.get("username", "")
    privacy = me.get("can_read_all_group_messages")
    print(f"  ✅ متصل شد: {name} (@{username})")
    if privacy is False:
        print("  ⚠️  حالت حریم خصوصی گروه روشن است — در گروه لینک‌ها را نمی‌بیند!")
        print("     @BotFather → /mybots → Bot Settings → Group Privacy → Turn off")
    elif privacy is True:
        print("  ✅ ربات همه پیام‌های گروه را می‌بیند.")
    return True, ""


def set_env_value(lines: list[str], key: str, value: str) -> list[str]:
    """مقدار یک کلید را در محتوای .env جایگزین (یا اضافه) می‌کند."""
    pattern = re.compile(rf"^{re.escape(key)}\s*=")
    out: list[str] = []
    replaced = False
    for line in lines:
        if pattern.match(line):
            if not replaced:
                out.append(f"{key}={value}")
                replaced = True
            continue
        out.append(line)
    if not replaced:
        out.append(f"{key}={value}")
    return out


def main() -> int:
    print("=" * 60)
    print("  تنظیم ربات دانلودر تلگرام")
    print("=" * 60)

    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    elif EXAMPLE_PATH.exists():
        lines = EXAMPLE_PATH.read_text(encoding="utf-8").splitlines()
        print("\n[*] فایل .env نبود؛ از .env.example ساخته می‌شود.")
    else:
        print("\n[!] هیچ‌کدام از .env و .env.example پیدا نشد.")
        return 1

    # --- توکن -------------------------------------------------------
    print("\n" + "-" * 60)
    print("  گام ۱: توکن ربات")
    print("-" * 60)
    print("اگر توکن نداری: در تلگرام به @BotFather پیام بده → /newbot")
    print("یک نام و یوزرنیم (ختم به bot) انتخاب کن. توکن را اینجا بچسبان.\n")

    token = ""
    for attempt in range(3):
        raw = ask("توکن ربات: ")
        # اگر کسی «BOT_TOKEN=...» را کپی کرد، پاک‌سازی کن
        if raw.lower().startswith("bot_token="):
            raw = raw.split("=", 1)[1].strip()

        if not TOKEN_RE.match(raw):
            print("  ❌ فرمت توکن درست نیست. باید شبیه این باشد: 123456789:AAHdq...")
            if attempt == 2:
                return 1
            continue

        print("  [*] بررسی توکن با تلگرام...")
        ok, message = verify_token(raw)
        if not ok:
            print(f"  ❌ {message}")
            if attempt == 2:
                print("\n  توکن را از @BotFather دوباره بگیر و مطمئن شو کامل کپی شده.")
                return 1
            continue
        if message:
            print(f"  ℹ️  {message}")
        token = raw
        break

    # --- آیدی ادمین -------------------------------------------------
    print("\n" + "-" * 60)
    print("  گام ۲: آیدی عددی ادمین (خودت)")
    print("-" * 60)
    print("آیدی عددی‌ات را از @userinfobot بگیر.")
    print("اگر چند ادمین داری، با کاما جدا کن: 111111111,222222222\n")

    admin_ids = ""
    for attempt in range(3):
        raw = ask("آیدی عددی: ")
        if raw.lower().startswith("admin_ids="):
            raw = raw.split("=", 1)[1].strip()
        parts = [p.strip() for p in raw.replace("،", ",").split(",") if p.strip()]
        if parts and all(p.isdigit() for p in parts):
            admin_ids = ",".join(parts)
            break
        print("  ❌ فقط عدد (و در صورت چند نفر، کاما).")
        if attempt == 2:
            return 1

    # --- نوشتن .env --------------------------------------------------
    print("\n" + "-" * 60)
    lines = set_env_value(lines, "BOT_TOKEN", token)
    lines = set_env_value(lines, "ADMIN_IDS", admin_ids)
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"  ✅ ذخیره شد در: {ENV_PATH.name}")
    print("\n" + "=" * 60)
    print("  گام بعدی")
    print("=" * 60)
    print("  ۱) بررسی سلامت:   check_setup.bat")
    print("  ۲) اجرای ربات:     run.bat")
    print("  ۳) در گروه ربات را ادمین کن و یک لینک پیست کن")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())