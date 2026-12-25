"""apis/registration_info.py のテスト。SPEC.md 3.17。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.registration_info import (
    RegistrationInfoData,
    enrich_registration_info_data,
    fetch_registration_info,
)
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

URL = f"{BASE_URL}/registration_info/2020008423"

#: Swagger定義の応答例に、年金の値を補ったもの
SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "filingDate": "20200122",
    "registrationNumber": "6691280",
    "registrationDate": "20200414",
    "decisionDate": "20200302",
    "appealTrialDecisiondDate": "",
    "rightPersonInformation": [
        {"rightPersonCd": "718000266", "rightPersonName": "特許庁長官"}
    ],
    "inventionTitle": "管理システム及び管理方法",
    "numberOfClaims": "015",
    "expireDate": "20400122",
    "nextPensionPaymentDate": "20230414",
    "lastPaymentYearly": "03",
    "erasureIdentifier": "00",
    "disappearanceDate": "",
    "updateDate": "20210205",
}


def _enrich(**changes: object) -> dict:
    data = RegistrationInfoData.model_validate({**SAMPLE_DATA, **changes}).model_dump()
    return enrich_registration_info_data(data)


@pytest.mark.respx(assert_all_called=False)
async def test_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )
    payload = await fetch_registration_info(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )
    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "registration_info"
    data = payload["data"]
    assert data["registrationDate_iso"] == "2020-04-14"
    assert data["updateDate_iso"] == "2021-02-05"
    assert data["nextPensionPaymentDate_iso"] == "2023-04-14"
    assert "appealTrialDecisiondDate_iso" not in data
    assert data["rightPersonInformation"][0]["rightPersonName"] == "特許庁長官"
    assert data["erasureIdentifier_name"] == "抹消されていない"
    assert data["summary"]["rightsStatus"] == "存続期間満了日：20400122"

    again = await fetch_registration_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert again["source"] == "cache"
    assert again["data"] == data
    assert route.call_count == 1


def test_erased_right() -> None:
    data = _enrich(erasureIdentifier="01", disappearanceDate="20230414")
    assert data["summary"]["rightsStatus"] == "権利消滅（年金不納による抹消、2023-04-14）"


@pytest.mark.respx(assert_all_called=False)
async def test_not_registered(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )
    payload = await fetch_registration_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload["ok"] is True
    assert payload["found"] is False


async def test_daily_limit_is_400(quota: QuotaManager) -> None:
    assert (await quota.get_status("registration_info")).daily_limit == 400
