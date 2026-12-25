"""apis/applicant_attorney_cd.py・applicant_attorney.py のテスト。SPEC.md 3.18, 3.19。"""

from __future__ import annotations

from urllib.parse import quote

import httpx
import pytest

from patent_mcp.apis.applicant_attorney import fetch_applicant_code, normalize_applicant_name
from patent_mcp.apis.applicant_attorney_cd import fetch_applicant_name

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

pytestmark = pytest.mark.respx(assert_all_called=False)

NAME_URL = f"{BASE_URL}/applicant_attorney_cd/718000266"


def code_url(name: str) -> str:
    return f"{BASE_URL}/applicant_attorney/{quote(name, safe='')}"


def respond(status_code: str, data: dict | None = None) -> httpx.Response:
    return httpx.Response(200, json=api_response_body(status_code=status_code, data=data or {}))


async def test_name_from_code(respx_mock, jpo_client, quota, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(NAME_URL).mock(
        return_value=respond("100", {"applicantAttorneyName": "特許庁長官"})
    )
    first = await fetch_applicant_name(
        client=jpo_client, quota=quota, applicant_code=" ７１８０００２６６ "
    )
    assert first["ok"] is True
    assert first["found"] is True
    assert first["input"]["normalized"] == "718000266"
    assert first["data"] == {"applicantAttorneyName": "特許庁長官"}
    assert first["jplatpat_url"] is None

    second = await fetch_applicant_name(
        client=jpo_client, quota=quota, applicant_code="718000266"
    )
    assert second["source"] == "cache"
    assert second["data"] == first["data"]
    assert route.call_count == 1

    await fetch_applicant_name(
        client=jpo_client, quota=quota, applicant_code="718000266", force_refresh=True
    )
    assert route.call_count == 2


@pytest.mark.parametrize("code", ["", "12345678", "1234567890", "71800026a", "718/00266"])
async def test_invalid_code_does_not_call_api(respx_mock, jpo_client, quota, code) -> None:
    payload = await fetch_applicant_name(client=jpo_client, quota=quota, applicant_code=code)
    assert payload["ok"] is False
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


async def test_code_from_name(respx_mock, jpo_client, quota, no_sleep) -> None:
    """半角は全角にして検索し、同名の申請人が複数いれば全て返す。"""
    mock_token_endpoint(respx_mock)
    found = [
        {"applicantAttorneyCd": "111111111", "name": "ＡＢＣ株式会社"},
        {"applicantAttorneyCd": "222222222", "name": "ＡＢＣ株式会社"},
    ]
    route = respx_mock.get(code_url("ＡＢＣ株式会社")).mock(
        return_value=respond("100", {"applicantAttorney": found})
    )
    payload = await fetch_applicant_code(
        client=jpo_client, quota=quota, applicant_name="ABC株式会社"
    )
    assert payload["data"]["applicantAttorney"] == found
    assert payload["input"] == {"original": "ABC株式会社", "normalized": "ＡＢＣ株式会社"}
    assert "ＡＢＣ株式会社" in payload["warnings"][0]

    again = await fetch_applicant_code(
        client=jpo_client, quota=quota, applicant_name="ＡＢＣ株式会社"
    )
    assert again["source"] == "cache"
    assert again["warnings"] == []
    assert route.call_count == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" 特許庁長官 ", "特許庁長官"),
        ("特許 太郎", "特許　太郎"),
        ("A/B, C:D|E?", "Ａ／Ｂ，　Ｃ：Ｄ｜Ｅ？"),
        ("ｶﾞﾗｽ工業", "ガラス工業"),
        ("（株）髙﨑", "（株）髙﨑"),
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_applicant_name(raw) == expected


@pytest.mark.parametrize("name", ["", "　 ", "特許\t太郎", "特許\n太郎"])
async def test_invalid_name_does_not_call_api(respx_mock, jpo_client, quota, name) -> None:
    payload = await fetch_applicant_code(client=jpo_client, quota=quota, applicant_name=name)
    assert payload["error"]["kind"] == "validation"
    assert respx_mock.calls.call_count == 0


async def test_name_not_found_explains_exact_match(
    respx_mock, jpo_client, quota, no_sleep
) -> None:
    mock_token_endpoint(respx_mock)
    respx_mock.get(code_url("無い会社")).mock(return_value=respond("107"))
    payload = await fetch_applicant_code(
        client=jpo_client, quota=quota, applicant_name="無い会社"
    )
    assert payload["ok"] is True
    assert payload["found"] is False
    assert "完全一致" in payload["message"]


async def test_api_error_and_local_quota(respx_mock, jpo_client, quota, no_sleep) -> None:
    mock_token_endpoint(respx_mock)
    route = respx_mock.get(NAME_URL).mock(return_value=respond("203"))
    payload = await fetch_applicant_name(
        client=jpo_client, quota=quota, applicant_code="718000266"
    )
    assert payload["ok"] is False
    assert payload["error"]["kind"] == "quota_exceeded"

    await quota.set_remote_remaining("applicant_attorney_cd", 0)
    calls = route.call_count
    blocked = await fetch_applicant_name(
        client=jpo_client, quota=quota, applicant_code="718000266"
    )
    assert blocked["error"]["kind"] == "quota_exceeded"
    assert route.call_count == calls


@pytest.mark.parametrize("api_name", ["applicant_attorney", "applicant_attorney_cd"])
async def test_daily_limit_is_400(quota, api_name: str) -> None:
    assert (await quota.get_status(api_name)).daily_limit == 400
