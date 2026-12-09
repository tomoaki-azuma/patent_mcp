"""特許庁APIのトークン取得・更新（SPEC.md 3.2）。

アクセストークンは発行から1時間、リフレッシュトークンは発行から8時間有効
（確認先：docs/DECISIONS.md 1章、https://www.rise-pat.com/posts/sdjcqrhzo）。
安全マージンを取って、それより早めに更新する。
"""

from __future__ import annotations

import asyncio
import time

import httpx

from .config import Settings

# 実際の有効期限（1時間／8時間）より早めに切り替えるための安全マージン
ACCESS_TOKEN_TTL_SECONDS = 50 * 60
REFRESH_TOKEN_TTL_SECONDS = int(7.5 * 60 * 60)


class AuthError(Exception):
    """無効な認証情報（212相当）など、設定ミスによるエラー。リトライしない。"""


class TokenManager:
    """トークンのメモリキャッシュと更新を担う。並行呼び出しは asyncio.Lock で排他する。"""

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._client = client
        self._lock = asyncio.Lock()
        self._access_token: str | None = None
        self._access_expires_at: float = 0.0
        self._refresh_token: str | None = None
        self._refresh_expires_at: float = 0.0

    async def get_access_token(self) -> str:
        """有効なアクセストークンを返す。必要ならrefreshまたは再ログインする。"""
        if self._has_valid_access_token():
            return self._access_token  # type: ignore[return-value]

        async with self._lock:
            if self._has_valid_access_token():
                return self._access_token  # type: ignore[return-value]
            if self._has_valid_refresh_token():
                try:
                    await self._do_refresh()
                    return self._access_token  # type: ignore[return-value]
                except AuthError:
                    pass
            await self._do_login()
            return self._access_token  # type: ignore[return-value]

    async def invalidate_and_refresh(self) -> str:
        """statusCode 210（無効なトークン）を受けた際に呼ぶ。

        refresh → 失敗したら再ログイン、という手順で新しいアクセストークンを返す。
        呼び出し側（client.py）はこれを使って1回だけAPI呼び出しをリトライする。
        """
        async with self._lock:
            self._access_token = None
            if self._has_valid_refresh_token():
                try:
                    await self._do_refresh()
                    return self._access_token  # type: ignore[return-value]
                except AuthError:
                    pass
            await self._do_login()
            return self._access_token  # type: ignore[return-value]

    def _has_valid_access_token(self) -> bool:
        return self._access_token is not None and time.monotonic() < self._access_expires_at

    def _has_valid_refresh_token(self) -> bool:
        return self._refresh_token is not None and time.monotonic() < self._refresh_expires_at

    async def _do_login(self) -> None:
        if not (self._settings.jpo_token_url and self._settings.jpo_username and self._settings.jpo_password):
            raise AuthError(
                "特許庁APIの認証情報（JPO_TOKEN_URL/JPO_USERNAME/JPO_PASSWORD）が設定されていません。"
            )
        response = await self._client.post(
            self._settings.jpo_token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "password",
                "username": self._settings.jpo_username,
                "password": self._settings.jpo_password,
            },
        )
        self._apply_token_response(response)

    async def _do_refresh(self) -> None:
        response = await self._client.post(
            self._settings.jpo_token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
            },
        )
        self._apply_token_response(response)

    def _apply_token_response(self, response: httpx.Response) -> None:
        if response.status_code >= 400:
            raise AuthError(
                f"特許庁APIのトークン取得に失敗しました（HTTP {response.status_code}）。"
                "無効な認証情報です。.envの設定を確認してください。"
            )
        body = response.json()
        access_token = body.get("access_token")
        if not access_token:
            raise AuthError("トークン応答に access_token が含まれていません。")

        now = time.monotonic()
        self._access_token = access_token
        self._access_expires_at = now + ACCESS_TOKEN_TTL_SECONDS

        refresh_token = body.get("refresh_token")
        if refresh_token:
            self._refresh_token = refresh_token
            self._refresh_expires_at = now + REFRESH_TOKEN_TTL_SECONDS
