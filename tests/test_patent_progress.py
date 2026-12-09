"""apis/patent_progress.py のテスト（加工処理・キャッシュ・要約）。SPEC.md 3.7, 6.5。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.patent_progress import fetch_patent_progress
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

APP_PROGRESS_URL = f"{BASE_URL}/app_progress/2020008423"

SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "inventionTitle": "テスト発明",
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
async def test_fetch_patent_progress_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["source"] == "api"
    assert payload["input"]["normalized"] == "2020008423"

    data = payload["data"]
    assert data["filingDate_iso"] == "2020-03-10"
    assert data["applicantAttorney"][0]["applicantAttorneyClass_name"] == "出願人"

    docs = data["bibliographyInformation"][0]["documentList"]
    # legalDate 昇順
    assert [d["legalDate"] for d in docs] == ["20200310", "20210501"]
    assert docs[0]["documentSeparator_name"] == "書誌"
    assert docs[1]["documentSeparator_name"] == "起案書"

    summary = data["summary"]
    assert summary["inventionTitle"] == "テスト発明"
    assert summary["applicants"] == ["テスト株式会社"]
    assert summary["latestDocumentDescription"] == "特許査定"
    assert summary["latestDocumentDate"] == "20210501"

    # 2回目はキャッシュから返る（APIは呼ばれない）
    payload2 = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_validation_error_does_not_call_api(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False
    assert "該当する" in payload["message"]


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_force_refresh_bypasses_cache(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    await fetch_patent_progress(client=jpo_client, quota=quota, application_number="2020008423")
    await fetch_patent_progress(
        client=jpo_client,
        quota=quota,
        application_number="2020008423",
        force_refresh=True,
    )

    assert route.call_count == 2
