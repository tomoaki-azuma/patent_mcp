"""apis/divisional_app_info.py のテスト。SPEC.md 3.9。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.divisional_app_info import fetch_divisional_app_info
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

DIVISIONAL_APP_INFO_URL = f"{BASE_URL}/divisional_app_info/2007035937"

SAMPLE_DATA = {
    "applicationNumber": "2007035937",
    "parentApplicationInformation": {
        "parentApplicationNumber": "2005012345",
        "filingDate": "20050110",
    },
    "divisionalApplicationInformation": [
        {
            "applicationNumber": "2007035937",
            "publicationNumber": "",
            "registrationNumber": "1234567",
            "erasureIdentifier": "00",
            "expireDate": "20250110",
            "disappearanceDate": "",
            "divisionalGeneration": "1",
        }
    ],
}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_divisional_app_info_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(DIVISIONAL_APP_INFO_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_divisional_app_info(
        client=jpo_client, quota=quota, application_number="特願2007-035937"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "divisional_app_info"

    data = payload["data"]
    assert data["parentApplicationInformation"]["filingDate_iso"] == "2005-01-10"
    divisional = data["divisionalApplicationInformation"][0]
    assert divisional["expireDate_iso"] == "2025-01-10"
    # erasureIdentifier（コード表05310）に*_nameを併記する
    assert divisional["erasureIdentifier_name"] == "抹消されていない"
    # app_progress系と異なりsummaryは付けない
    assert "summary" not in data

    # 2回目はキャッシュから返る
    payload2 = await fetch_divisional_app_info(
        client=jpo_client, quota=quota, application_number="2007035937"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_divisional_app_info_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_divisional_app_info(
        client=jpo_client, quota=quota, application_number="実願2007-035937"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_divisional_app_info_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(DIVISIONAL_APP_INFO_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_divisional_app_info(
        client=jpo_client, quota=quota, application_number="2007035937"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_divisional_app_info_quota_limit_is_60(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    """SPEC.md 3.6：divisional_app_infoの1日の上限は60回（他APIの800回より少ない）。"""
    status = await quota.get_status("divisional_app_info")
    assert status.daily_limit == 60
