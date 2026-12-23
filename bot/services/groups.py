"""مدیریت رفتار ربات در گروه‌ها: ضد اسپم، ضد تکرار، و کارهای اخیر."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass


@dataclass
class RecentJob:
    """آخرین دانلود یک لینک در یک چت، برای تغییر کیفیت و جلوگیری از تکرار."""

    token: str
    chat_id: int
    user_id: int
    url: str
    quality_key: str
    created_at: float
    message_id: int | None = None


class GroupSettings:
    """وضعیت درون‌حافظه‌ای گروه‌ها (همه اختیاری و قابل تنظیم)."""

    def __init__(self) -> None:
        # (chat_id, user_id) -> monotonic timestamp آخرین دانلود
        self._last_download: dict[tuple[int, int], float] = {}
        # chat_id -> {url: monotonic timestamp} در حال دانلود
        self._active: dict[int, dict[str, float]] = {}
        # chat_id -> تعداد دانلود همزمان
        self._concurrent: dict[int, int] = {}
        # token -> RecentJob
        self._recent: dict[str, RecentJob] = {}

    # -- ضد اسپم ---------------------------------------------------------
    def cooldown_remaining(self, chat_id: int, user_id: int, cooldown: int) -> int:
        """ثانیه باقی‌مانده تا اجازه دانلود بعدی؛ 0 یعنی آزاد است."""
        if cooldown <= 0:
            return 0
        last = self._last_download.get((chat_id, user_id))
        if last is None:
            return 0
        elapsed = time.monotonic() - last
        remaining = cooldown - elapsed
        return max(0, int(remaining) + 1) if remaining > 0 else 0

    def mark_download(self, chat_id: int, user_id: int) -> None:
        self._last_download[(chat_id, user_id)] = time.monotonic()

    def clear_cooldown(self, chat_id: int, user_id: int) -> None:
        self._last_download.pop((chat_id, user_id), None)

    # -- ضد تکرار لینک ---------------------------------------------------
    def is_active(self, chat_id: int, url: str) -> bool:
        self._purge_active()
        return url in self._active.get(chat_id, {})

    def begin_active(self, chat_id: int, url: str) -> None:
        self._active.setdefault(chat_id, {})[url] = time.monotonic()

    def end_active(self, chat_id: int, url: str) -> None:
        bucket = self._active.get(chat_id)
        if bucket:
            bucket.pop(url, None)
            if not bucket:
                self._active.pop(chat_id, None)

    def _purge_active(self, ttl: int = 1800) -> None:
        cutoff = time.monotonic() - ttl
        for chat_id in list(self._active):
            bucket = {u: t for u, t in self._active[chat_id].items() if t >= cutoff}
            if bucket:
                self._active[chat_id] = bucket
            else:
                self._active.pop(chat_id, None)

    # -- محدودیت همزمانی گروه --------------------------------------------
    def concurrent(self, chat_id: int) -> int:
        return self._concurrent.get(chat_id, 0)

    def enter(self, chat_id: int) -> int:
        value = self._concurrent.get(chat_id, 0) + 1
        self._concurrent[chat_id] = value
        return value

    def leave(self, chat_id: int) -> int:
        value = max(0, self._concurrent.get(chat_id, 1) - 1)
        if value:
            self._concurrent[chat_id] = value
        else:
            self._concurrent.pop(chat_id, None)
        return value

    # -- کارهای اخیر (برای دکمه تغییر کیفیت) ------------------------------
    def remember(self, job: RecentJob) -> None:
        self._purge_recent()
        self._recent[job.token] = job

    def get_recent(self, token: str) -> RecentJob | None:
        self._purge_recent()
        return self._recent.get(token)

    def forget(self, token: str) -> None:
        self._recent.pop(token, None)

    def set_message_id(self, token: str, message_id: int) -> None:
        job = self._recent.get(token)
        if job:
            job.message_id = message_id

    def _purge_recent(self, ttl: int = 3600) -> None:
        cutoff = time.monotonic() - ttl
        for token in [t for t, j in self._recent.items() if j.created_at < cutoff]:
            self._recent.pop(token, None)


group_settings = GroupSettings()


def make_token(url: str, chat_id: int, user_id: int) -> str:
    """توکن کوتاه و یکتا برای یک کار دانلود."""
    raw = f"{url}|{chat_id}|{user_id}|{time.time_ns()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


__all__ = [
    "GroupSettings",
    "RecentJob",
    "group_settings",
    "make_token",
]
