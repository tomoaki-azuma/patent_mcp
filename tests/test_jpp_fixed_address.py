"""apis/jpp_fixed_address.py のテスト。SPEC.md 3.13。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.jpp_fixed_address import fetch_jpp_fixed_address
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

JPP_FIXED_ADDRESS_URL = f"{BASE_URL}/jpp_fixed_address/2020008423"

SAMPLE_DATA = {"URL": "https://www.j-platpat.inpit.go.jp/example/2020008423"}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_jpp_fixed_address_success_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(JPP_FIXED_ADDRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_jpp_fixed_address(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "jpp_fixed_address"
    assert payload["data"]["URL"] == SAMPLE_DATA["URL"]
    # 自分自身への案内は付けない
    assert "jplatpat" not in payload["message"].lower()

    # 2回目はキャッシュから返る
    payload2 = await fetch_jpp_fixed_address(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_jpp_fixed_address_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_jpp_fixed_address(
        client=jpo_client, quota=quota, application_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_jpp_fixed_address_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(JPP_FIXED_ADDRESS_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_jpp_fixed_address(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


async def test_quota_limit_is_400(quota: QuotaManager) -> None:
    """SPEC.md 3.6：jpp_fixed_addressの1日の上限は400回。"""
    status = await quota.get_status("jpp_fixed_address")
    assert status.daily_limit == 400
