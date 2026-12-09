"""apis/pct_national_phase_application_number.py のテスト。SPEC.md 3.14。"""

from __future__ import annotations

import httpx
import pytest

from patent_mcp.apis.pct_national_phase_application_number import (
    fetch_pct_national_phase_application_number,
)
from patent_mcp.client import JpoApiClient
from patent_mcp.quota import QuotaManager

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

INTERNATIONAL_APP_URL = (
    f"{BASE_URL}/pct_national_phase_application_number/international_application/JP2020012345"
)
INTERNATIONAL_PUB_URL = (
    f"{BASE_URL}/pct_national_phase_application_number/international_publication/WO2020123456"
)

SAMPLE_DATA = {"applicationNumber": "2020008423"}


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_by_international_application_success_and_caches(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(INTERNATIONAL_APP_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_pct_national_phase_application_number(
        client=jpo_client,
        quota=quota,
        kind="international_application",
        case_number="PCT/JP2020/012345",
    )

    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["api"] == "pct_national_phase_application_number"
    assert payload["input"]["kind"] == "international_application"
    assert payload["input"]["normalized"] == "JP2020012345"
    assert payload["data"]["applicationNumber"] == "2020008423"
    # applicationNumber（2020008423）からローカル生成したJ-PlatPat固定URL。
    # messageだけでなく、message本文に頼らず拾えるトップレベルのjplatpat_urlにも入る。
    expected_url = "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-2020-008423/10/ja"
    assert expected_url in payload["message"]
    assert payload["jplatpat_url"] == expected_url

    # 2回目はキャッシュから返る
    payload2 = await fetch_pct_national_phase_application_number(
        client=jpo_client,
        quota=quota,
        kind="international_application",
        case_number="JP2020012345",
    )
    assert payload2["source"] == "cache"
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_by_international_publication(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(INTERNATIONAL_PUB_URL).mock(
        return_value=httpx.Response(
            200, json=api_response_body(status_code="100", data=SAMPLE_DATA)
        )
    )

    payload = await fetch_pct_national_phase_application_number(
        client=jpo_client,
        quota=quota,
        kind="international_publication",
        case_number="WO2020/123456",
    )

    assert payload["ok"] is True
    assert payload["input"]["kind"] == "international_publication"
    assert payload["input"]["normalized"] == "WO2020123456"


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_unknown_kind(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_pct_national_phase_application_number(
        client=jpo_client, quota=quota, kind="unknown", case_number="JP2020012345"
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_validation_error(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager
) -> None:
    payload = await fetch_pct_national_phase_application_number(
        client=jpo_client,
        quota=quota,
        kind="international_application",
        case_number="not-a-valid-number",
    )

    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


@pytest.mark.respx(assert_all_called=False)
async def test_fetch_not_found(
    respx_mock, jpo_client: JpoApiClient, quota: QuotaManager, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(INTERNATIONAL_APP_URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="107"))
    )

    payload = await fetch_pct_national_phase_application_number(
        client=jpo_client,
        quota=quota,
        kind="international_application",
        case_number="JP2020012345",
    )

    assert payload["ok"] is True
    assert payload["found"] is False


async def test_quota_limit_is_400(quota: QuotaManager) -> None:
    """SPEC.md 3.6：pct_national_phase_application_numberの1日の上限は400回。"""
    status = await quota.get_status("pct_national_phase_application_number")
    assert status.daily_limit == 400
