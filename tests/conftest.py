from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from patent_mcp.auth import TokenManager
from patent_mcp.client import JpoApiClient
from patent_mcp.config import Settings
from patent_mcp.quota import QuotaManager

TOKEN_URL = "https://auth.example.jpo.go.jp/token"
BASE_URL = "https://ip-data.jpo.go.jp/api/patent/v1"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        jpo_api_base_url=BASE_URL,
        jpo_token_url=TOKEN_URL,
        jpo_username="test-user",
        jpo_password="test-pass",
        quota_db_path=str(tmp_path / "quota.db"),
        files_dir=str(tmp_path / "files"),
        cache_ttl_hours=24,
        quota_warn_ratio=0.1,
        _env_file=None,
    )


@pytest.fixture
def quota(settings: Settings) -> QuotaManager:
    return QuotaManager(settings)


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def token_manager(settings: Settings, http_client: httpx.AsyncClient) -> TokenManager:
    return TokenManager(settings, http_client)


@pytest.fixture
def jpo_client(
    settings: Settings,
    http_client: httpx.AsyncClient,
    token_manager: TokenManager,
    quota: QuotaManager,
) -> JpoApiClient:
    return JpoApiClient(settings, http_client, token_manager, quota)


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    """リトライの指数バックオフを待たずにテストを高速化する。"""

    async def _immediate(_seconds: float) -> None:
        return None

    monkeypatch.setattr("patent_mcp.client.asyncio.sleep", _immediate)


def mock_token_endpoint(
    respx_mock,
    access_token: str = "access-token-1",
    refresh_token: str = "refresh-token-1",
) -> None:
    respx_mock.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_in": 3600,
            },
        )
    )


def api_response_body(
    status_code: str = "100",
    data: dict | None = None,
    remain: str = "799",
    error_message: str = "",
) -> dict:
    return {
        "result": {
            "statusCode": status_code,
            "errorMessage": error_message,
            "remainAccessCount": remain,
            "data": data or {},
        }
    }
