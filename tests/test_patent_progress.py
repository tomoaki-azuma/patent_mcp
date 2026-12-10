"""apis/patent_progress.py のテスト（加工処理・キャッシュ・要約）。SPEC.md 3.7, 6.5。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.patent_progress import fetch_patent_progress
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

APP_PROGRESS_URL = f"{BASE_URL}/app_progress/2020008423"
PUBLICATION_LOOKUP_URL = f"{BASE_URL}/case_number_reference/publication/2018045864"
RESOLVED_APP_PROGRESS_URL = f"{BASE_URL}/app_progress/2016179691"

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
    # documentCode（コード表C0840/C0860）に*_nameを併記する。docs[1]はlegalDate昇順で
    # documentCode="A01"（docs[1]="20210501"のA01="特許査定"）、docs[0]は未知のA00なので
    # 変換しない。
    assert docs[1]["documentCode"] == "A01"
    assert docs[1]["documentCode_name"] == "特許査定"
    assert "documentCode_name" not in docs[0]

    summary = data["summary"]
    assert summary["inventionTitle"] == "テスト発明"
    assert summary["applicants"] == ["テスト株式会社"]
    assert summary["latestDocumentDescription"] == "特許査定"
    assert summary["latestDocumentDate"] == "20210501"

    # J-PlatPat固定URL（出願番号からローカル生成）がmessageと、message本文に頼らず
    # 拾えるトップレベルのjplatpat_urlキーの両方に含まれる
    expected_url = "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-2020-008423/10/ja"
    assert expected_url in payload["message"]
    assert payload["jplatpat_url"] == expected_url

    # 2回目はキャッシュから返る（APIは呼ばれない）
    payload2 = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    assert payload2["source"] == "cache"
    assert payload2["jplatpat_url"] == expected_url
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_accepts_publication_number(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """公開番号（特開2018-045864）を渡すと、case_number_referenceで出願番号
    （特願2016-179691）に自動変換してからapp_progressを呼ぶ。SPEC.md 7章参照。"""
    mock_token_endpoint(respx_mock)
    cnr_route = respx_mock.get(PUBLICATION_LOOKUP_URL).mock(
        return_value=httpx.Response(
            200,
            json=api_response_body(
                status_code="100",
                data={"applicationNumber": "2016179691", "publicationNumber": "2018045864"},
            ),
        )
    )
    progress_route = respx_mock.get(RESOLVED_APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200,
            json=api_response_body(
                status_code="100", data={**SAMPLE_DATA, "applicationNumber": "2016179691"}
            ),
        )
    )

    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="特開2018-045864"
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["input"]["original"] == "特開2018-045864"
    assert payload["input"]["normalized"] == "2016179691"
    assert any("公開番号として解釈し" in w for w in payload["warnings"])
    assert cnr_route.call_count == 1
    assert progress_route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_publication_number_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(PUBLICATION_LOOKUP_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="特開2018-045864"
    )

    assert payload["ok"] is True
    assert payload["found"] is False
    assert "見つかりませんでした" in payload["message"]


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


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_cache_reapplies_current_enrich_and_message(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """キャッシュには生データのみ保存し、enrich・messageはキャッシュ経由でも毎回
    現在のロジックで作り直す（docs/DECISIONS.md参照。summary・J-PlatPat URLの案内が
    古いロジックのまま固定されないことの確認）。"""
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload1 = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )
    payload2 = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload2["source"] == "cache"
    assert route.call_count == 1
    assert payload2["data"]["summary"] == payload1["data"]["summary"]
    assert (
        "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-2020-008423/10/ja"
        in payload2["message"]
    )


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_patent_progress_ignores_legacy_cache_without_raw_data(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    """raw_dataを持たない旧形式のキャッシュ（移行前にmessage込みで保存されたもの）は
    無視してAPIを呼び直す。実運用でロジック変更後も古いmessageが返り続けていた
    問題（ユーザー報告）の再発防止確認。"""
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(APP_PROGRESS_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )
    await quota.set_cache(
        "app_progress",
        "2020008423",
        {"ok": True, "found": True, "message": "古いmessage", "data": {}},
    )

    payload = await fetch_patent_progress(
        client=jpo_client, quota=quota, application_number="2020008423"
    )

    assert payload["source"] == "api"
    assert route.call_count == 1
    assert "古いmessage" not in payload["message"]
