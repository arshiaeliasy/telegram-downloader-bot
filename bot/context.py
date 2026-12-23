"""وضعیت مشترک برنامه: تنظیمات، دیتابیس، کارهای در انتظار انتخاب کیفیت."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import Settings
from .database import Database
from .services.downloader import MediaInfo


@dataclass
class PendingJob:
    """لینکی که منتظر انتخاب کیفیت توسط کاربر است."""

    token: str
    user_id: int
    chat_id: int
    url: str
    info: MediaInfo
    quality_keys: list[str]
    created_at: float = field(default_factory=time.time)

    def is_expired(self, ttl: int = 900) -> bool:
        return (time.time() - self.created_at) > ttl


class AppContext:
    def __init__(self, settings: Settings, db: Database):
        self.settings = settings
        self.db = db
        self._pending: dict[str, PendingJob] = {}

    # -- کارهای در انتظار ------------------------------------------------
    def add_pending(self, job: PendingJob) -> None:
        self._purge_expired()
        self._pending[job.token] = job

    def get_pending(self, token: str) -> PendingJob | None:
        job = self._pending.get(token)
        if job and job.is_expired():
            self._pending.pop(token, None)
            return None
        return job

    def pop_pending(self, token: str) -> PendingJob | None:
        return self._pending.pop(token, None)

    def _purge_expired(self) -> None:
        for token in [t for t, j in self._pending.items() if j.is_expired()]:
            self._pending.pop(token, None)

    @property
    def pending_count(self) -> int:
        return len(self._pending)
