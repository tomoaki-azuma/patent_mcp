"""apis/app_progress_simple.py のテスト。SPEC.md 3.8。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.app_progress_simple import fetch_patent_progress_simple
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

APP_PROGRESS_SIMPLE_URL = f"{BASE_URL}/app_progress_simple/2020008423"

# app_progressと異なり、priorityRightInformation/parentApplicationInformation/
# divisionalApplicationInformationを含まない（SPEC.md 3.8）
SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "inventionTitle": "テスト発明（シンプル版）",
    "applicantAttorney": [
        {
            "applicantAttorneyCd": "123456789",
            "repeatNumber": "001",
            "name": "テスト株式会社",
            "applicantAttorneyClass": "1",
        }
    ],
    "filingDate": "20200310",
    "registrationNumber": "",
    "registrationDate": "",
    "bibliographyInformation": [
        {
            "numberType": "01",
            "number": "2020008423",
            "documentList": [
                {
                    "legalDate": "20210501",
                    "irirFlg": "0",
                    "availabilityFlag": "1",
                    "documentCode": "A01",
                    "documentDescription": "特許査定",
                    "documentSeparator": "K",
                },
                {
                    "legalDate": "20200310",
                    "irirFlg": "0",
                    "availabilityFlag": "1",
                    "documentCode": "A00",
                    "documentDescription": "出願書",
                    "documentSeparator": "S",
                },
            ],
        }
    ],
}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_simple_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_SIMPLE_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_patent_progress_simple(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "app_progress_simple"
    assert payload["source"] == "api"

    data = payload["data"]
    assert data["filingDate_iso"] == "2020-03-10"
    assert data["applicantAttorney"][0]["applicantAttorneyClass_name"] == "出願人"
    # app_progressと異なり、優先権・原出願・分割出願の情報は存在しない
    assert "priorityRightInformation" not in data
    assert "parentApplicationInformation" not in data
    assert "divisionalApplicationInformation" not in data

    docs = data["bibliographyInformation"][0]["documentList"]
    assert [d["legalDate"] for d in docs] == ["20200310", "20210501"]
    assert docs[1]["documentSeparator_name"] == "起案書"

    summary = data["summary"]
    assert summary["inventionTitle"] == "テスト発明（シンプル版）"
    assert summary["latestDocumentDescription"] == "特許査定"

    # 2回目はキャッシュから返る
    payload2 = await fetch_patent_progress_simple(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_simple_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_patent_progress_simple(
        client=jpo_client, quota=quota, application_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_simple_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APP_PROGRESS_SIMPLE_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_patent_progress_simple(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_simple_quota_is_independent_of_app_progress(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """app_progressとapp_progress_simpleは別APIとしてカウントされる（SPEC.md 3.6）。"""
    mock_token_endpoint(respx_mock)
    respx_mock.get(APP_PROGRESS_SIMPLE_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA, remain="799")
        )
    )

    await fetch_patent_progress_simple(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    simple_status = await quota.get_status("app_progress_simple")
    full_status = await quota.get_status("app_progress")
    assert simple_status.used_today == 1
    assert full_status.used_today == 0
