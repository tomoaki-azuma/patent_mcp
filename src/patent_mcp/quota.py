"""アクセス上限・残回数の管理、レスポンスキャッシュ（SPEC.md 6章）。

SQLite（既定 `/data/quota.db`）に、API毎・日次（JST 0時リセット）の
呼び出し回数と、API が返した最新の残回数、レスポンスキャッシュを保持する。
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import Settings

JST = ZoneInfo("Asia/Tokyo")


class QuotaExceededError(Exception):
    """事前ブロック：残回数が0のためAPIを呼ばずに止める（SPEC.md 6.3）。"""

    def __init__(self, api_name: str, daily_limit: int) -> None:
        self.api_name = api_name
        self.daily_limit = daily_limit
        super().__init__(
            f"1日のアクセス上限（{daily_limit}回）に達しました。"
            "明日0時（JST）以降に再度お試しください。"
        )


def _today_str() -> str:
    return datetime.now(JST).date().isoformat()


@dataclass
class QuotaStatus:
    api_name: str
    daily_limit: int
    used_today: int
    remaining: int | None
    remote_remaining: int | None
    remote_fetched_at: str | None
    warning: str | None


class QuotaManager:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._db_path = Path(settings.quota_db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS usage_counts (
                    api_name TEXT NOT NULL,
                    usage_date TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (api_name, usage_date)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS remote_remain (
                    api_name TEXT PRIMARY KEY,
                    remaining INTEGER,
                    fetched_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS response_cache (
                    api_name TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (api_name, cache_key)
                )
                """
            )

    # --- 日次呼び出し回数（自前カウント） ---

    def _sync_increment_usage(self, api_name: str) -> int:
        today = _today_str()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_counts (api_name, usage_date, count)
                VALUES (?, ?, 1)
                ON CONFLICT(api_name, usage_date) DO UPDATE SET count = count + 1
                """,
                (api_name, today),
            )
            row = conn.execute(
                "SELECT count FROM usage_counts WHERE api_name = ? AND usage_date = ?",
                (api_name, today),
            ).fetchone()
            return int(row["count"]) if row else 1

    async def increment_usage(self, api_name: str) -> int:
        return await asyncio.to_thread(self._sync_increment_usage, api_name)

    def _sync_get_usage_today(self, api_name: str) -> int:
        today = _today_str()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count FROM usage_counts WHERE api_name = ? AND usage_date = ?",
                (api_name, today),
            ).fetchone()
            return int(row["count"]) if row else 0

    async def get_usage_today(self, api_name: str) -> int:
        return await asyncio.to_thread(self._sync_get_usage_today, api_name)

    # --- APIが最後に返した残回数 ---

    def _sync_set_remote_remaining(self, api_name: str, remaining: int) -> None:
        now = datetime.now(JST).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO remote_remain (api_name, remaining, fetched_at)
                VALUES (?, ?, ?)
                ON CONFLICT(api_name) DO UPDATE SET remaining = ?, fetched_at = ?
                """,
                (api_name, remaining, now, remaining, now),
            )

    async def set_remote_remaining(self, api_name: str, remaining: int | None) -> None:
        if remaining is None:
            return
        await asyncio.to_thread(self._sync_set_remote_remaining, api_name, remaining)

    def _sync_get_remote_remaining(self, api_name: str) -> tuple[int | None, str | None]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT remaining, fetched_at FROM remote_remain WHERE api_name = ?",
                (api_name,),
            ).fetchone()
            if row is None:
                return None, None
            return row["remaining"], row["fetched_at"]

    async def get_remote_remaining(self, api_name: str) -> tuple[int | None, str | None]:
        return await asyncio.to_thread(self._sync_get_remote_remaining, api_name)

    def _sync_decrement_remote_remaining(self, api_name: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE remote_remain SET remaining = MAX(remaining - 1, 0)
                WHERE api_name = ? AND substr(fetched_at, 1, 10) = ?
                """,
                (api_name, _today_str()),
            )

    async def decrement_remote_remaining(self, api_name: str) -> None:
        """残回数を返さない応答（Zip）を受けたとき、当日分の保存値を1減らす。"""
        await asyncio.to_thread(self._sync_decrement_remote_remaining, api_name)

    # --- 事前ブロック・警告判定（SPEC.md 6.3, 6.4） ---

    async def get_status(self, api_name: str) -> QuotaStatus:
        limit = self._settings.daily_limit(api_name)
        used = await self.get_usage_today(api_name)
        remote_remaining, remote_fetched_at = await self.get_remote_remaining(api_name)

        # 残回数は日次でリセットされるため、当日に取得した値だけを使う。前日以前の値を
        # 使うと、残回数0が保存された後、翌日以降も事前ブロックが解除されなくなる。
        is_today = (remote_fetched_at or "")[:10] == _today_str()
        if remote_remaining is not None and is_today:
            remaining = remote_remaining
        elif limit > 0:
            remaining = max(limit - used, 0)
        else:
            remaining = None

        warning = None
        if remaining is not None and limit > 0 and remaining <= limit * self._settings.quota_warn_ratio:
            warning = f"本日の残りアクセス回数が少なくなっています（残り{remaining}回／上限{limit}回）。"

        return QuotaStatus(
            api_name=api_name,
            daily_limit=limit,
            used_today=used,
            remaining=remaining,
            remote_remaining=remote_remaining,
            remote_fetched_at=remote_fetched_at,
            warning=warning,
        )

    async def ensure_available(self, api_name: str) -> QuotaStatus:
        """呼び出し前の事前ブロック。残回数0なら QuotaExceededError を投げる。"""
        status = await self.get_status(api_name)
        if status.remaining is not None and status.remaining <= 0:
            raise QuotaExceededError(api_name, status.daily_limit)
        return status

    # --- レスポンスキャッシュ（SPEC.md 6.5） ---

    def _sync_get_cache(self, api_name: str, cache_key: str) -> tuple[dict, str] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload, fetched_at FROM response_cache "
                "WHERE api_name = ? AND cache_key = ?",
                (api_name, cache_key),
            ).fetchone()
        if row is None:
            return None
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        ttl = timedelta(hours=self._settings.cache_ttl_hours)
        if datetime.now(JST) - fetched_at > ttl:
            return None
        return json.loads(row["payload"]), row["fetched_at"]

    async def get_cache(self, api_name: str, cache_key: str) -> tuple[dict, str] | None:
        return await asyncio.to_thread(self._sync_get_cache, api_name, cache_key)

    def _sync_set_cache(self, api_name: str, cache_key: str, payload: dict) -> str:
        now = datetime.now(JST).isoformat()
        encoded = json.dumps(payload, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO response_cache (api_name, cache_key, fetched_at, payload)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(api_name, cache_key) DO UPDATE SET fetched_at = ?, payload = ?
                """,
                (api_name, cache_key, now, encoded, now, encoded),
            )
        return now

    async def set_cache(self, api_name: str, cache_key: str, payload: dict) -> str:
        return await asyncio.to_thread(self._sync_set_cache, api_name, cache_key, payload)
