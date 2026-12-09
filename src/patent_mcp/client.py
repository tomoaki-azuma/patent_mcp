"""特許庁APIへの共通呼び出し処理（SPEC.md 5章, 7.5）。

Content-Type に応じてパーサを選ぶ構造にする。Phase 1 では JSON のみ実装し、
XML／Zip（Phase 3 対象）は NotImplementedError とする。
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from .auth import AuthError, TokenManager
from .config import Settings
from .errors import (
    NO_DATA_STATUS_CODES,
    ErrorKind,
    ToolError,
    classify_api_status,
    classify_http_error,
    network_error,
)
from .quota import QuotaManager

logger = logging.getLogger(__name__)

# SPEC.md 5.2：302/303/5xx/通信エラーは指数バックオフで最大2回（1秒→3秒）
RETRY_BACKOFFS: tuple[float, ...] = (1.0, 3.0)
TOKEN_INVALID_STATUS_CODE = "210"


class ApiCallResult:
    def __init__(
        self,
        *,
        ok: bool,
        found: bool,
        status_code: str | None,
        remain_access_count: int | None,
        data: dict | None,
        error: ToolError | None,
        warnings: list[str] | None = None,
    ) -> None:
        self.ok = ok
        self.found = found
        self.status_code = status_code
        self.remain_access_count = remain_access_count
        self.data = data
        self.error = error
        self.warnings = warnings or []


def _parse_remain_access_count(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


class JpoApiClient:
    """特許庁APIへの共通呼び出し処理。トークン更新・リトライ・残回数の反映を行う。"""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient,
        token_manager: TokenManager,
        quota_manager: QuotaManager,
    ) -> None:
        self._settings = settings
        self._http = http_client
        self._tokens = token_manager
        self._quota = quota_manager

    async def get_json(self, api_name: str, path: str) -> ApiCallResult:
        """JSON系APIの共通呼び出し（Phase1はJSONのみ対応）。"""
        url = f"{self._settings.jpo_api_base_url.rstrip('/')}/{path.lstrip('/')}"

        attempt = 0
        token_retry_used = False

        while True:
            try:
                access_token = await self._tokens.get_access_token()
            except AuthError as exc:
                return self._auth_error_result(exc)

            await self._quota.increment_usage(api_name)
            try:
                response = await self._http.get(
                    url, headers={"Authorization": f"Bearer {access_token}"}
                )
            except httpx.HTTPError:
                logger.warning("特許庁APIへの通信エラー: %s", url, exc_info=True)
                if attempt < len(RETRY_BACKOFFS):
                    await asyncio.sleep(RETRY_BACKOFFS[attempt])
                    attempt += 1
                    continue
                return self._error_result(network_error())

            content_type = response.headers.get("content-type", "")
            if content_type and "json" not in content_type.lower():
                raise NotImplementedError(
                    "JSON以外のレスポンス（XML/Zip）はPhase1では未実装です。Phase3で対応します。"
                )

            try:
                body = response.json()
            except ValueError:
                body = {}

            result_obj = body.get("result", {}) if isinstance(body, dict) else {}
            status_code = result_obj.get("statusCode")
            remain = _parse_remain_access_count(result_obj.get("remainAccessCount"))
            await self._quota.set_remote_remaining(api_name, remain)

            if response.status_code == 200:
                if status_code == "100":
                    return ApiCallResult(
                        ok=True,
                        found=True,
                        status_code=status_code,
                        remain_access_count=remain,
                        data=result_obj.get("data"),
                        error=None,
                    )
                if status_code in NO_DATA_STATUS_CODES:
                    return ApiCallResult(
                        ok=True,
                        found=False,
                        status_code=status_code,
                        remain_access_count=remain,
                        data=result_obj.get("data"),
                        error=None,
                    )
                err = classify_api_status(response.status_code, status_code or "999")
                if err.retryable and attempt < len(RETRY_BACKOFFS):
                    await asyncio.sleep(RETRY_BACKOFFS[attempt])
                    attempt += 1
                    continue
                return self._error_result(err, remain)

            if response.status_code == 401 and status_code == TOKEN_INVALID_STATUS_CODE:
                if not token_retry_used:
                    token_retry_used = True
                    try:
                        await self._tokens.invalidate_and_refresh()
                    except AuthError as exc:
                        return self._auth_error_result(exc)
                    continue
                err = classify_http_error(response.status_code, status_code)
                return self._error_result(err, remain)

            err = classify_http_error(response.status_code, status_code)
            if err.retryable and attempt < len(RETRY_BACKOFFS):
                await asyncio.sleep(RETRY_BACKOFFS[attempt])
                attempt += 1
                continue
            return self._error_result(err, remain)

    @staticmethod
    def _error_result(err: ToolError, remain: int | None = None) -> ApiCallResult:
        return ApiCallResult(
            ok=False,
            found=False,
            status_code=err.api_status_code,
            remain_access_count=remain,
            data=None,
            error=err,
            warnings=err.warnings,
        )

    @staticmethod
    def _auth_error_result(exc: AuthError) -> ApiCallResult:
        err = ToolError(message=str(exc), kind=ErrorKind.AUTH_INVALID_CREDENTIALS)
        return ApiCallResult(
            ok=False,
            found=False,
            status_code=None,
            remain_access_count=None,
            data=None,
            error=err,
        )
