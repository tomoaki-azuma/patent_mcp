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
            # コード表07010の値。出願番号JP2016182538の実API確認（2026-12-09）で
            # 実際にこの値が返ってくることを確認済み（docs/DECISIONS.md参照）。
            "citationType": "19",
            "citationOrder": "1",
            "documentNumber": "JP2015123456A",
        },
        {
            "draftDate": "20210601",
            "citationType": "22",
            "citationOrder": "2",
            "documentNumber": "JP2016234567A",
        },
    ],
    "nonPatentDoc": [
        {
            "draftDate": "20210601",
            "citationType": "31",
            "citationOrder": "3",
            # コード表07060の値（Swagger定義由来、実データ未検証）
            "documentType": "ZZD",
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
    # citationType（コード表07010）は*_nameを併記する
    assert data["patentDoc"][0]["citationType_name"] == "拒絶理由"
    assert data["patentDoc"][1]["citationType_name"] == "拒絶査定"
    assert data["nonPatentDoc"][0]["citationType_name"] == "特許査定／登録査定"
    assert data["nonPatentDoc"][0]["documentType_name"] == "国内雑誌"
    assert data["nonPatentDoc"][0]["issueCountryCd_name"] == "日本"
    assert data["nonPatentDoc"][0]["issueDateType_name"] == "発行日"
    assert "summary" not in data

    # 2回目はキャッシュから返る
    payload2 = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_cite_doc_info_unknown_code_values_are_not_converted(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """コード表に無い値は変換せず、元の値のまま返す。"""
    mock_token_endpoint(respx_mock)
    unknown_data = {
        "applicationNumber": "2020008423",
        "patentDoc": [
            {
                "draftDate": "20210601",
                "citationType": "ZZ",
                "citationOrder": "1",
                "documentNumber": "JP2015123456A",
            }
        ],
        "nonPatentDoc": [],
    }
    respx_mock.get(CITE_DOC_INFO_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=unknown_data)
        )
    )

    payload = await fetch_cite_doc_info(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    data = payload["data"]
    assert data["patentDoc"][0]["citationType"] == "ZZ"
    assert "citationType_name" not in data["patentDoc"][0]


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
