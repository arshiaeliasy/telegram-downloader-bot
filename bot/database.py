"""لایه پایگاه‌داده SQLite: آمار کاربران و محدودیت دانلود روزانه."""

from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT,
    joined_at     TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at  TEXT NOT NULL DEFAULT (datetime('now')),
    is_blocked    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    platform    TEXT NOT NULL,
    url         TEXT NOT NULL,
    title       TEXT,
    quality     TEXT,
    size_bytes  INTEGER,
    status      TEXT NOT NULL,
    error       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_downloads_user_day
    ON downloads (user_id, created_at);

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id  INTEGER NOT NULL,
    day      TEXT NOT NULL,
    count    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);
"""


class Database:
    """دسترسی thread-safe به SQLite (ربات async است ولی SDK sync کار می‌کند)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    # -- زیرساخت ---------------------------------------------------------
    def _execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- کاربران ---------------------------------------------------------
    def upsert_user(self, user_id: int, username: str | None, first_name: str | None) -> None:
        self._execute(
            """
            INSERT INTO users (user_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username     = excluded.username,
                first_name   = excluded.first_name,
                last_seen_at = datetime('now')
            """,
            (user_id, username, first_name),
        )

    def is_blocked(self, user_id: int) -> bool:
        rows = self._query("SELECT is_blocked FROM users WHERE user_id = ?", (user_id,))
        return bool(rows and rows[0]["is_blocked"])

    def set_blocked(self, user_id: int, blocked: bool) -> None:
        self._execute(
            "UPDATE users SET is_blocked = ? WHERE user_id = ?",
            (1 if blocked else 0, user_id),
        )

    def list_user_ids(self, *, include_blocked: bool = False) -> list[int]:
        sql = "SELECT user_id FROM users"
        if not include_blocked:
            sql += " WHERE is_blocked = 0"
        return [int(row["user_id"]) for row in self._query(sql)]

    # -- محدودیت روزانه ---------------------------------------------------
    def get_today_usage(self, user_id: int) -> int:
        today = date.today().isoformat()
        rows = self._query(
            "SELECT count FROM daily_usage WHERE user_id = ? AND day = ?",
            (user_id, today),
        )
        return int(rows[0]["count"]) if rows else 0

    def increment_usage(self, user_id: int) -> int:
        today = date.today().isoformat()
        self._execute(
            """
            INSERT INTO daily_usage (user_id, day, count) VALUES (?, ?, 1)
            ON CONFLICT(user_id, day) DO UPDATE SET count = count + 1
            """,
            (user_id, today),
        )
        return self.get_today_usage(user_id)

    def remaining_quota(self, user_id: int, daily_limit: int) -> int | None:
        """None یعنی بدون محدودیت."""
        if daily_limit <= 0:
            return None
        return max(0, daily_limit - self.get_today_usage(user_id))

    # -- ثبت دانلود ------------------------------------------------------
    def log_download(
        self,
        user_id: int,
        platform: str,
        url: str,
        title: str | None = None,
        quality: str | None = None,
        size_bytes: int | None = None,
        status: str = "ok",
        error: str | None = None,
    ) -> None:
        self._execute(
            """
            INSERT INTO downloads (user_id, platform, url, title, quality, size_bytes, status, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, platform, url, title, quality, size_bytes, status, error),
        )

    # -- آمار ------------------------------------------------------------
    def stats(self) -> dict:
        total_users = self._query("SELECT COUNT(*) AS c FROM users")[0]["c"]
        today = date.today().isoformat()
        rows = self._query(
            """
            SELECT
                COUNT(*)                                        AS total,
                SUM(CASE WHEN status = 'ok'    THEN 1 ELSE 0 END) AS ok,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS failed,
                SUM(CASE WHEN date(created_at) = ? THEN 1 ELSE 0 END) AS today
            FROM downloads
            """,
            (today,),
        )[0]
        by_platform = {
            r["platform"]: r["c"]
            for r in self._query(
                "SELECT platform, COUNT(*) AS c FROM downloads GROUP BY platform"
            )
        }
        return {
            "users": total_users,
            "downloads_total": rows["total"] or 0,
            "downloads_ok": rows["ok"] or 0,
            "downloads_failed": rows["failed"] or 0,
            "downloads_today": rows["today"] or 0,
            "by_platform": by_platform,
        }
