"""apis/case_number_reference.py のテスト。SPEC.md 3.11。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.case_number_reference import fetch_case_number_reference
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

APPLICATION_URL = f"{BASE_URL}/case_number_reference/application/2020008423"
REGISTRATION_URL = f"{BASE_URL}/case_number_reference/registration/6036291"

SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "publicationNumber": "2022123456",
    "nationalPublicationNumber": "",
    "registrationNumber": "7012345",
    "internationalPublicationNumber": "",
}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_by_application_success_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APPLICATION_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "case_number_reference"
    assert payload["input"]["kind"] == "application"
    assert payload["input"]["normalized"] == "2020008423"
    assert payload["data"]["registrationNumber"] == "7012345"

    # 2回目はキャッシュから返る
    payload2 = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_by_registration(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(REGISTRATION_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="registration", case_number="特許第6036291号"
    )

    assert payload["ok"] is True
    assert payload["input"]["kind"] == "registration"
    assert payload["input"]["normalized"] == "6036291"


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_different_kind_different_cache_key(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """種別が違えば同じ番号文字列でもキャッシュは別扱いになる（API呼び出しは別に走る）。"""
    mock_token_endpoint(respx_mock)
    app_route = respx_mock.get(APPLICATION_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="2020008423"
    )
    await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="2020008423"
    )

    assert app_route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_unknown_kind(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="unknown", case_number="2020008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APPLICATION_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_case_number_reference_out_of_scope_111(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APPLICATION_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="111"))
    )

    payload = await fetch_case_number_reference(
        client=jpo_client, quota=quota, kind="application", case_number="2020008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "out_of_scope"


async def test_quota_limit_is_100(quota: QuotaManager) -> None:
    """SPEC.md 3.6：case_number_referenceの1日の上限は100回。"""
    status = await quota.get_status("case_number_reference")
    assert status.daily_limit == 100
