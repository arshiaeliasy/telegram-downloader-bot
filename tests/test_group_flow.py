"""تست رفتار ربات در گروه با اشیای جعلی (بدون نیاز به تلگرام).

سناریوها:
  1) کسی در گروه لینک می‌گذارد → دانلود خودکار + ریپلای روی همان پیام
  2) پیام وضعیت بعد از پایان حذف می‌شود
  3) دکمه تغییر کیفیت ساخته می‌شود
  4) لینک تکراری همزمان دو بار دانلود نمی‌شود
  5) ضد اسپم کار می‌کند
  6) چت خصوصی همچنان دکمه‌های انتخاب کیفیت را نشان می‌دهد
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

import os  # noqa: E402

os.environ.setdefault("BOT_TOKEN", "123456789:FAKE")
os.environ.setdefault("ADMIN_IDS", "999")

from telegram import Chat  # noqa: E402
from telegram.constants import ChatType  # noqa: E402

from bot.handlers import media  # noqa: E402
from bot.services.downloader import DownloadResult, MediaInfo  # noqa: E402
from bot.services.groups import group_settings  # noqa: E402
from bot.utils import safe_rmtree  # noqa: E402

PASSED = 0
FAILED = 0
EVENTS: list[str] = []
TEXTS: list[str] = []


def said(fragment: str) -> bool:
    """آیا این متن در هیچ پیام/ویرایشی گفته شده؟"""
    return any(fragment in text for text in TEXTS)


def check(label: str, actual, expected) -> None:
    global PASSED, FAILED
    if actual == expected:
        PASSED += 1
        print(f"  [OK]   {label}")
    else:
        FAILED += 1
        print(f"  [FAIL] {label}\n         انتظار: {expected!r}\n         نتیجه : {actual!r}")


# ---------------------------------------------------------------------------
# اشیای جعلی
# ---------------------------------------------------------------------------


class FakeChat:
    def __init__(self, chat_id: int, chat_type) -> None:
        self.id = chat_id
        self.type = chat_type


class FakeMessage:
    """پیام جعلی که فقط چیزهایی را دارد که هندلر استفاده می‌کند."""

    def __init__(self, chat: FakeChat, text: str = "", message_id: int = 100) -> None:
        self.chat = chat
        self.chat_id = chat.id
        self.text = text
        self.message_id = message_id
        self.replies: list[dict] = []
        self._deleted = False

    async def reply_text(self, text: str, **kwargs) -> "FakeMessage":
        self.replies.append({"text": text, "kwargs": kwargs, "deleted": False})
        TEXTS.append(text)
        EVENTS.append(f"reply:{text[:28]}")
        return self

    async def edit_text(self, text: str, **kwargs) -> "FakeMessage":
        TEXTS.append(text)
        EVENTS.append(f"edit:{text[:28]}")
        return self

    async def delete(self) -> None:
        self._deleted = True
        EVENTS.append("delete")

    @property
    def deleted(self) -> bool:
        return self._deleted


class FakeUser:
    def __init__(self, user_id: int, name: str = "Ali") -> None:
        self.id = user_id
        self.username = "ali"
        self.first_name = name


class FakeUpdate:
    def __init__(self, message: FakeMessage, user: FakeUser) -> None:
        self.effective_message = message
        self.effective_user = user
        self.effective_chat = message.chat
        self.message = message
        self.callback_query = None


class FakeQuery:
    """CallbackQuery جعلی."""

    def __init__(self, data: str, user: FakeUser, message: FakeMessage | None = None) -> None:
        self.data = data
        self.from_user = user
        self.message = message
        self.answers: list[tuple[str, bool]] = []

    async def answer(self, text: str = "", show_alert: bool = False) -> None:
        self.answers.append((text, show_alert))
        EVENTS.append(f"answer:{text[:20]}")


class FakeBotData(dict):
    pass


class FakeApplication:
    def __init__(self, settings, db) -> None:
        self.bot_data = {"settings": settings, "db": db, "ctx": _FakeCtx()}


class _FakeCtx:
    def add_pending(self, job):
        EVENTS.append("add_pending")

    def pop_pending(self, token):
        return None


class FakeBot:
    """ربات جعلی که فقط send_* را ثبت می‌کند."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []
        self._next_id = 5000

    def _record(self, kind: str, kwargs: dict) -> FakeMessage:
        self.sent.append((kind, kwargs))
        EVENTS.append(f"bot:{kind}:reply_to={kwargs.get('reply_to_message_id')}")
        TEXTS.append(str(kwargs.get("text") or kwargs.get("caption") or ""))
        self._next_id += 1
        return FakeMessage(
            FakeChat(kwargs.get("chat_id", 0), ChatType.SUPERGROUP),
            str(kwargs.get("text", "")),
            message_id=self._next_id,
        )

    async def send_message(self, **kwargs):
        return self._record("message", kwargs)

    async def send_video(self, video=None, **kwargs):
        return self._record("video", kwargs)

    async def send_audio(self, audio=None, **kwargs):
        return self._record("audio", kwargs)

    async def send_document(self, document=None, **kwargs):
        return self._record("document", kwargs)

    async def send_photo(self, photo=None, **kwargs):
        return self._record("photo", kwargs)


class FakeContext:
    def __init__(self, application) -> None:
        self.application = application
        self.bot = FakeBot()
        self.user_data = {}


# ---------------------------------------------------------------------------
# جانشین‌های دانلودر و ارسال‌کننده
# ---------------------------------------------------------------------------

FAKE_FILES: list[Path] = []


async def fake_extract(url: str):
    EVENTS.append("extract")
    return MediaInfo(
        url=url,
        platform="youtube",
        title="ویدئوی تست",
        uploader="کانال تست",
        duration=120,
        raw={"formats": [{"height": 1080, "acodec": "aac"}, {"height": 720, "acodec": "aac"}]},
    )


async def fake_download(url, quality_key, job_dir, progress_cb=None, cancel_check=None):
    EVENTS.append(f"download:{quality_key}")
    job_dir = Path(job_dir)
    job_dir.mkdir(parents=True, exist_ok=True)
    out = job_dir / f"video_{quality_key}.mp4"
    out.write_bytes(b"x" * 2048)
    FAKE_FILES.append(out)
    return DownloadResult(ok=True, files=[out], title="ویدئوی تست", total_bytes=2048)


async def fake_send_files(message, files, caption=None, *, quote=True, silent=False):
    EVENTS.append(f"send:quote={quote}:silent={silent}")
    await message.reply_text(f"[ویدئو] {caption or ''}")
    return len(files), []


def install_fakes(settings) -> None:
    media.downloader.extract_info = fake_extract
    media.downloader.download = fake_download
    media.sender.send_files = fake_send_files

    async def no_flash(target, text, keep=False):
        EVENTS.append(f"flash:{text[:20]}")
        await target.reply_text(text)

    media._flash = no_flash


# ---------------------------------------------------------------------------
# تست‌ها
# ---------------------------------------------------------------------------


async def test_group_auto_download(settings, db) -> None:
    print("\n== ۱) پیست لینک در گروه ==")
    EVENTS.clear()
    TEXTS.clear()
    group_settings._last_download.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)

    chat = FakeChat(-1001234567890, ChatType.SUPERGROUP)
    message = FakeMessage(chat, "https://youtu.be/abc123", message_id=555)
    user = FakeUser(4242)
    update = FakeUpdate(message, user)

    await media.handle_message(update, context)

    check("اطلاعات استخراج شد", "extract" in EVENTS, True)
    check("دانلود خودکار انجام شد", any(e.startswith("download:") for e in EVENTS), True)
    check("فایل ارسال شد", any(e.startswith("send:") for e in EVENTS), True)
    check("ارسال به‌صورت ریپلای", "send:quote=True:silent=False" in EVENTS, True)
    check("پیام وضعیت پاک شد", "delete" in EVENTS, True)
    check("دکمه تغییر کیفیت ساخته شد", said("کیفیت فعلی"), True)


async def test_no_duplicate(settings, db) -> None:
    print("\n== ۲) لینک تکراری همزمان ==")
    EVENTS.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)
    chat = FakeChat(-100999, ChatType.SUPERGROUP)
    url = "https://youtu.be/dup123"

    # علامت‌گذاری به‌عنوان «در حال دانلود»
    group_settings.begin_active(chat.id, url)
    message = FakeMessage(chat, url, message_id=600)
    await media.handle_message(FakeUpdate(message, FakeUser(1)), context)
    group_settings.end_active(chat.id, url)

    check("دانلود دوباره انجام نشد", any(e.startswith("download:") for e in EVENTS), False)


async def test_cooldown(settings, db) -> None:
    print("\n== ۳) ضد اسپم ==")
    EVENTS.clear()
    TEXTS.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)
    chat = FakeChat(-100777, ChatType.GROUP)
    user = FakeUser(777)

    # اولین دانلود
    await media.handle_message(
        FakeUpdate(FakeMessage(chat, "https://youtu.be/first", 700), user), context
    )
    first_downloads = [e for e in EVENTS if e.startswith("download:")]
    check("دانلود اول انجام شد", len(first_downloads), 1)

    # بلافاصله لینک دوم → باید رد شود
    EVENTS.clear()
    await media.handle_message(
        FakeUpdate(FakeMessage(chat, "https://youtu.be/second", 701), user), context
    )
    check("دانلود دوم رد شد", any(e.startswith("download:") for e in EVENTS), False)
    check("پیام صبر کردن داده شد", said("ثانیه دیگر"), True)


async def test_group_message_not_link(settings, db) -> None:
    print("\n== ۴) پیام بدون لینک در گروه ==")
    EVENTS.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)
    chat = FakeChat(-100555, ChatType.SUPERGROUP)

    await media.handle_message(
        FakeUpdate(FakeMessage(chat, "سلام بچه‌ها چه خبر", 800), FakeUser(5)), context
    )
    check("ربات در گروه ساکت ماند", len(EVENTS), 0)


async def test_private_shows_quality(settings, db) -> None:
    print("\n== ۵) چت خصوصی: دکمه‌های کیفیت ==")
    EVENTS.clear()
    group_settings._last_download.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)
    chat = FakeChat(4242, ChatType.PRIVATE)
    message = FakeMessage(chat, "https://youtu.be/priv123", message_id=900)

    await media.handle_message(FakeUpdate(message, FakeUser(4242)), context)

    check("کیفیت انتخاب شد", "add_pending" in EVENTS, True)
    check("هنوز دانلود نشده", any(e.startswith("download:") for e in EVENTS), False)
    check("کیفیت‌ها نمایش داده شد", said("کیفیت مورد نظر"), True)


async def test_quality_change_button(settings, db) -> None:
    """زدم دکمه «تغییر کیفیت» → دانلود با کیفیت جدید و ارسال روی همان پیام لینک."""
    print("\n== ۷) دکمه تغییر کیفیت در گروه ==")
    EVENTS.clear()
    TEXTS.clear()
    group_settings._last_download.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)

    chat = FakeChat(-100222, ChatType.SUPERGROUP)
    link_message = FakeMessage(chat, "https://youtu.be/quality1", message_id=1200)
    user = FakeUser(6001)

    # ثبت یک دانلود قبلی در حافظه گروه
    from bot.services.groups import RecentJob, make_token

    token = make_token(link_message.text, chat.id, user.id)
    group_settings.remember(
        RecentJob(
            token=token,
            chat_id=chat.id,
            user_id=user.id,
            url=link_message.text,
            quality_key="best",
            created_at=__import__("time").monotonic(),
            message_id=1300,
        )
    )

    # پیام دکمه‌ها که به پیام اصلی ریپلای است
    hint = FakeMessage(chat, "کیفیت فعلی: best", message_id=1300)
    hint.reply_to_message = link_message

    query = FakeQuery(data=f"gq:{token}:720", user=user, message=hint)
    update = FakeUpdate(link_message, user)
    update.callback_query = query

    await media.on_group_quality(update, context)

    check("به کاربر پاسخ داده شد", len(query.answers) > 0, True)
    check("با ۷۲۰ دانلود شد", "download:720" in EVENTS, True)
    check("ویدئو ارسال شد", any(e.startswith("send:") for e in EVENTS), True)
    check("پیام دکمه‌ها پاک شد", hint.deleted, True)


async def test_target_message_adapter() -> None:
    print("\n== ۸) آداپتور ریپلای ==")
    calls: list[tuple] = []

    class FakeBot:
        async def send_message(self, **kw):
            calls.append(("message", kw))
            return "ok"

        async def send_video(self, video, **kw):
            calls.append(("video", kw))
            return "ok"

        async def send_document(self, document, **kw):
            calls.append(("document", kw))
            return "ok"

    target = media.TargetMessage(chat_id=-100, message_id=42, bot=FakeBot())

    await target.reply_text("سلام")
    await target.reply_video("file")
    await target.reply_document("doc")

    check("سه فراخوانی", len(calls), 3)
    check("متد درست برای متن", calls[0][0], "message")
    check("متد درست برای ویدئو", calls[1][0], "video")
    check("chat_id درست", calls[0][1]["chat_id"], -100)
    check("ریپلای روی پیام اصلی", calls[0][1]["reply_to_message_id"], 42)
    check("ویدئو هم ریپلای است", calls[1][1]["reply_to_message_id"], 42)
    check("reply_to_message خودش است", target.reply_to_message is target, True)

    try:
        target.edit_text("x")
        check("متد پشتیبانی‌نشده خطا داد", False, True)
    except AttributeError:
        check("متد پشتیبانی‌نشده خطا داد", True, True)


async def test_admin_bypass(settings, db) -> None:
    print("\n== ۹) ادمین از ضد اسپم معاف است ==")
    EVENTS.clear()
    group_settings._last_download.clear()
    app = FakeApplication(settings, db)
    context = FakeContext(app)
    chat = FakeChat(-100111, ChatType.GROUP)
    admin = FakeUser(settings.admin_ids[0])

    await media.handle_message(
        FakeUpdate(FakeMessage(chat, "https://youtu.be/a1", 1000), admin), context
    )
    EVENTS.clear()
    await media.handle_message(
        FakeUpdate(FakeMessage(chat, "https://youtu.be/a2", 1001), admin), context
    )
    check("ادمین بدون صبر دانلود کرد", any(e.startswith("download:") for e in EVENTS), True)


def _cleanup() -> None:
    for path in FAKE_FILES:
        safe_rmtree(path.parent)
    FAKE_FILES.clear()


async def main() -> int:
    from bot.config import settings
    from bot.database import Database

    tmp = PROJECT / ".test-tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    db = Database(tmp / "group_test.db")

    install_fakes(settings)

    print("=" * 55)
    print("  تست رفتار ربات در گروه")
    print("=" * 55)
    print(f"  گروه خودکار: {settings.group_auto_download}")
    print(f"  کیفیت خودکار: {settings.group_auto_quality}")
    print(f"  ضد اسپم: {settings.group_cooldown_seconds}s")
    print(f"  همزمانی: {settings.group_max_concurrent}")

    try:
        await test_group_auto_download(settings, db)
        await test_no_duplicate(settings, db)
        await test_cooldown(settings, db)
        await test_group_message_not_link(settings, db)
        await test_private_shows_quality(settings, db)
        await test_quality_change_button(settings, db)
        await test_target_message_adapter()
        await test_admin_bypass(settings, db)
    finally:
        _cleanup()
        db.close()

    print("\n" + "=" * 55)
    print(f"  نتیجه: {PASSED} موفق، {FAILED} ناموفق")
    print("=" * 55)
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
