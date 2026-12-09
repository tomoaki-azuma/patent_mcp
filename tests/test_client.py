"""client.py のテスト（respx で httpx 通信をモック）。SPEC.md 8章タスク10。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.client import JpoApiClient

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

APP_PROGRESS_URL = f"{BASE_URL}/app_progress/2020008423"


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_success(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data={"applicationNumber": "2020008423"})
        )
    )

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is True
    assert result.found is True
    assert result.remain_access_count == 799
    assert result.data == {"applicationNumber": "2020008423"}


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_no_data_107(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107", data={}))
    )

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is True
    assert result.found is False
    assert result.status_code == "107"


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_quota_exceeded_203(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="203", remain="0"))
    )

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is False
    assert result.error is not None
    assert result.error.kind.value == "quota_exceeded"
    assert result.remain_access_count == 0
    # 203はリトライ対象外。1回しか呼ばれない。
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_401_invalid_token_then_retry_succeeds(
    respx_mock, jpo_client: JpoApiClient, no_sleep
) -> None:
    mock_token_endpoint(respx_mock, access_token="access-1", refresh_token="refresh-1")

    responses = [
        httpx.Response(401, json=api_response_body(status_code="210", remain="")),
        httpx.Response(
            200, json=api_response_body(status_code="100", data={"applicationNumber": "2020008423"})
        ),
    ]
    route = respx_mock.get(APP_PROGRESS_URL).mock(side_effect=responses)

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is True
    assert result.found is True
    assert route.call_count == 2


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_429_high_load_retries_then_succeeds(
    respx_mock, jpo_client: JpoApiClient, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    responses = [
        httpx.Response(429, json=api_response_body(status_code="303", remain="")),
        httpx.Response(
            200, json=api_response_body(status_code="100", data={"applicationNumber": "2020008423"})
        ),
    ]
    route = respx_mock.get(APP_PROGRESS_URL).mock(side_effect=responses)

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is True
    assert route.call_count == 2


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_500_exhausts_retries(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(500, json=api_response_body(status_code="999", remain=""))
    )

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is False
    assert result.error is not None
    assert result.error.http_status == 500
    # 初回 + 最大2回リトライ = 3回
    assert route.call_count == 3


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_504_timeout(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(504, json=api_response_body(status_code="302", remain=""))
    )

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is False
    assert result.error is not None
    assert result.error.http_status == 504
    assert route.call_count == 3


@pytest.mark.respx(assert_all_called=False)
async def test_get_json_network_error(respx_mock, jpo_client: JpoApiClient, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(side_effect=httpx.ConnectError("boom"))

    result = await jpo_client.get_json("app_progress", "app_progress/2020008423")

    assert result.ok is False
    assert result.error is not None
    assert result.error.kind.value == "network_error"
    assert route.call_count == 3
