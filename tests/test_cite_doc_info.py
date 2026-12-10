"""apis/cite_doc_info.py のテスト。SPEC.md 3.12。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.cite_doc_info import fetch_cite_doc_info
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

CITE_DOC_INFO_URL = f"{BASE_URL}/cite_doc_info/2020008423"

SAMPLE_DATA = {
    "applicationNumber": "2020008423",
    "patentDoc": [
        {
            "draftDate": "20210601",
            "citationType": "X1",
            "citationOrder": "1",
            "documentNumber": "JP2015123456A",
        },
        {
            "draftDate": "20210601",
            "citationType": "Y1",
            "citationOrder": "2",
            "documentNumber": "JP2016234567A",
        },
    ],
    "nonPatentDoc": [
        {
            "draftDate": "20210601",
            "citationType": "A1",
            "citationOrder": "3",
            "documentType": "JNL",
            "authorName": "山田太郎",
            "paperTitle": "テスト論文",
            "publicationName": "テスト誌",
            "issueCountryCd": "JP",
            "publisher": "テスト出版",
            "issueDate": "20190401",
            "issueDateType": "1",
            "issueNumber": "第10号",
            "citationPages": "1-5",
        }
    ],
}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_cite_doc_info_success_enriches_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(CITE_DOC_INFO_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="特願2020-008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "cite_doc_info"

    data = payload["data"]
    assert len(data["patentDoc"]) == 2
    assert data["patentDoc"][0]["draftDate_iso"] == "2021-06-01"
    assert data["nonPatentDoc"][0]["issueDate_iso"] == "2019-04-01"
    # コード表未入手の項目は変換しない
    assert "citationType_name" not in data["patentDoc"][0]
    assert "summary" not in data

    # 2回目はキャッシュから返る
    payload2 = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_cite_doc_info_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="実願2020-008423"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_cite_doc_info_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(CITE_DOC_INFO_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["ok"] is True
    assert payload["found"] is False


async def test_quota_limit_is_100(quota: QuotaManager) -> None:
    """SPEC.md 3.6：cite_doc_infoの1日の上限は100回。"""
    status = await quota.get_status("cite_doc_info")
    assert status.daily_limit == 100
