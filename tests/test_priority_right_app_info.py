"""apis/priority_right_app_info.py のテスト。SPEC.md 3.10。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.priority_right_app_info import fetch_priority_right_app_info
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

PRIORITY_RIGHT_APP_INFO_URL = f"{BASE_URL}/priority_right_app_info/2020008423"

SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "priorityRightInformation": [
        {
            "parisPriorityApplicationNumber": "62/123456",
            "parisPriorityDate": "20190315",
            "parisPriorityCountryCd": "US",
            "nationalPriorityLawCd": "",
            "nationalPriorityApplicationNumber": "",
            "nationalPriorityInternationalApplicationNumber": "",
            "nationalPriorityDate": "",
        }
    ],
}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_priority_right_app_info_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(PRIORITY_RIGHT_APP_INFO_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_priority_right_app_info(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "priority_right_app_info"

    priority = payload["data"]["priorityRightInformation"][0]
    assert priority["parisPriorityDate_iso"] == "2019-03-15"
    assert priority["parisPriorityCountryCd"] == "US"
    assert "summary" not in payload["data"]

    # 2回目はキャッシュから返る
    payload2 = await fetch_priority_right_app_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_priority_right_app_info_national_priority_law_cd_is_converted(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """nationalPriorityLawCd（コード表01290）に*_nameを併記する。"""
    mock_token_endpoint(respx_mock)
    national_priority_data = {
        "applicationNumber": "2020008423",
        "priorityRightInformation": [
            {
                "parisPriorityApplicationNumber": "",
                "parisPriorityDate": "",
                "parisPriorityCountryCd": "",
                "nationalPriorityLawCd": "1",
                "nationalPriorityApplicationNumber": "2019012345",
                "nationalPriorityInternationalApplicationNumber": "",
                "nationalPriorityDate": "20190315",
            }
        ],
    }
    respx_mock.get(PRIORITY_RIGHT_APP_INFO_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=national_priority_data)
        )
    )

    payload = await fetch_priority_right_app_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    priority = payload["data"]["priorityRightInformation"][0]
    assert priority["nationalPriorityLawCd_name"] == "特許"


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_priority_right_app_info_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_priority_right_app_info(
        client=jpo_client, quota=quota, application_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_priority_right_app_info_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(PRIORITY_RIGHT_APP_INFO_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_priority_right_app_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_priority_right_app_info_quota_limit_is_60(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    """SPEC.md 3.6：priority_right_app_infoの1日の上限は60回。"""
    status = await quota.get_status("priority_right_app_info")
    assert status.daily_limit == 60
