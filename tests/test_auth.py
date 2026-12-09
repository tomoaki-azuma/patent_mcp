"""auth.py のテスト（SPEC.md 3.2）。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.auth import AuthError, TokenManager

from .conftest import TOKEN_URL, mock_token_endpoint


@pytest.mark.respx(assert_all_called=False)
async def test_get_access_token_logs_in_once(
    respx_mock, token_manager: TokenManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    token1 = await token_manager.get_access_token()
    token2 = await token_manager.get_access_token()

    assert token1 == "access-token-1"
    assert token1 == token2
    # 2回目はキャッシュされたアクセストークンを使うのでログインは1回だけ
    assert respx_mock.calls.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_invalid_credentials_raises_auth_error(respx_mock, token_manager: TokenManager) -> None:
    respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(401, json={}))

    with pytest.raises(AuthError):
        await token_manager.get_access_token()


@pytest.mark.respx(assert_all_called=False)
async def test_invalidate_and_refresh_uses_refresh_token(
    respx_mock, token_manager: TokenManager
) -> None:
    call_count = {"n": 0}

    def _responder(request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        body = request.content.decode()
        if "grant_type=password" in body:
            return httpx.Response(
                200, json={"access_token": "access-1", "refresh_token": "refresh-1"}
            )
        if "grant_type=refresh_token" in body:
            return httpx.Response(
                200, json={"access_token": "access-2", "refresh_token": "refresh-2"}
            )
        return httpx.Response(400, json={})

    respx_mock.post(TOKEN_URL).mock(side_effect=_responder)

    first = await token_manager.get_access_token()
    assert first == "access-1"

    refreshed = await token_manager.invalidate_and_refresh()
    assert refreshed == "access-2"
    assert call_count["n"] == 2
