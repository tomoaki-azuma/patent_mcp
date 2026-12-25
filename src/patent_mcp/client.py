"""特許庁APIへの共通呼び出し処理（SPEC.md 5章, 7.5）。

JSON系APIは `get_json`、Zip内XML系API（1-8〜1-10）は `get_zip` を使う。
認証・リトライ・残回数の反映は `_request` で共通化している。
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

#: Zipは書類実体を含み応答が大きくなりうるため、JSON系より長く待つ
ZIP_TIMEOUT_SECONDS = 120.0
#: Zipの先頭バイト。Content-Typeの値に依存せず成功応答を見分けるために使う
#: （"PK\x05\x06" は中身が空のZip）
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06")


def _is_trusted_download_url(url: str) -> bool:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return parsed.scheme == "https" and parsed.host.endswith((".amazonaws.com", ".jpo.go.jp"))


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
        content: bytes | None = None,
    ) -> None:
        self.ok = ok
        self.found = found
        self.status_code = status_code
        self.remain_access_count = remain_access_count
        self.data = data
        self.error = error
        self.warnings = warnings or []
        #: Zip系APIの成功時のみ、Zipのバイト列が入る
        self.content = content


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
        """JSON系APIの共通呼び出し。"""
        return await self._request(api_name, path, expect_zip=False)

    async def get_zip(self, api_name: str, path: str) -> ApiCallResult:
        """Zip系APIの共通呼び出し。成功時は `content` にZipのバイト列が入る。

        エラー・該当データなしの場合はJSONが返るため、`get_json` と同じ判定を通す。
        """
        return await self._request(api_name, path, expect_zip=True)

    async def _request(self, api_name: str, path: str, *, expect_zip: bool) -> ApiCallResult:
        url = f"{self._settings.jpo_api_base_url.rstrip('/')}/{path.lstrip('/')}"

        request_kwargs: dict = {"timeout": ZIP_TIMEOUT_SECONDS} if expect_zip else {}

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
                    url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    **request_kwargs,
                )
            except httpx.HTTPError:
                logger.warning("特許庁APIへの通信エラー: %s", url, exc_info=True)
                if attempt < len(RETRY_BACKOFFS):
                    await asyncio.sleep(RETRY_BACKOFFS[attempt])
                    attempt += 1
                    continue
                return self._error_result(network_error())

            if expect_zip:
                if response.status_code == 200 and response.content.startswith(_ZIP_SIGNATURES):
                    # Zip応答には remainAccessCount が無いため、保存済みの残回数を減らす
                    await self._quota.decrement_remote_remaining(api_name)
                    return ApiCallResult(
                        ok=True,
                        found=True,
                        status_code="100",
                        remain_access_count=None,
                        data=None,
                        error=None,
                        content=response.content,
                    )
            else:
                content_type = response.headers.get("content-type", "")
                if content_type and "json" not in content_type.lower():
                    raise NotImplementedError(
                        "JSON以外のレスポンスです。Zip系APIは get_zip を使ってください。"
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
                if status_code == "100" and not expect_zip:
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
                if status_code == "100":
                    # 合計10MB超のときは、ZipではなくダウンロードURLを含むJSONが返る（SPEC.md 3.15）
                    return await self._download_large_zip(result_obj.get("data"), remain)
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

    async def _download_large_zip(self, data: object, remain: int | None) -> ApiCallResult:
        """`data.URL`（署名付きの一時URL）からZipを取得する。特許庁APIの回数は消費しない。

        URLの先は外部ストレージ（S3）なので、特許庁のアクセストークンは送らない。
        """
        url = data.get("URL") if isinstance(data, dict) else None
        if not isinstance(url, str) or not _is_trusted_download_url(url):
            logger.error("Zipのダウンロード先URLが想定外の形式です。")
            return self._error_result(classify_api_status(200, "999"), remain)

        for attempt in range(len(RETRY_BACKOFFS) + 1):
            if attempt:
                await asyncio.sleep(RETRY_BACKOFFS[attempt - 1])
            try:
                response = await self._http.get(url, timeout=ZIP_TIMEOUT_SECONDS)
            except httpx.HTTPError as exc:
                logger.warning("Zipのダウンロードに失敗しました: %s", type(exc).__name__)
                continue
            if response.status_code == 200 and response.content.startswith(_ZIP_SIGNATURES):
                return ApiCallResult(
                    ok=True,
                    found=True,
                    status_code="100",
                    remain_access_count=remain,
                    data=None,
                    error=None,
                    content=response.content,
                )
            logger.warning("Zipのダウンロードに失敗しました: HTTP %s", response.status_code)
        return self._error_result(network_error(), remain)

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
