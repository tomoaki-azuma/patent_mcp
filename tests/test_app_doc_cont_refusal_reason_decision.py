"""特許発送書類取得APIのテスト。Zipは合成データで、実APIは呼ばない。

取得・保存・リトライ等の共通処理は test_app_doc_cont_opinion_amendment.py で確認している。
"""

from __future__ import annotations

import io
import zipfile

import httpx
import pytest

from patent_mcp.apis import app_doc_cont_refusal_reason_decision as api
from patent_mcp.apis._document_xml import parse_document_zip

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

NUMBER = "2007035937"
URL = f"{BASE_URL}/{api.API_NAME}/{NUMBER}"
ROOT = f"docContRefusalReasonDecision_{NUMBER}"


def notice(body_tag: str, date: str, content: str, *, rn: bool, bibliography: str = "") -> str:
    s = "-rn" if rn else ""
    return (
        '<?xml version="1.0" encoding="Shift_JIS"?>'
        f'<jp:notice-pat-exam{s} lang="ja" xmlns:jp="http://www.jpo.go.jp">'
        f'<jp:{body_tag}{s} jp:kind-of-law="patent">'
        f"<jp:document-name>書類名{body_tag[-3:]}</jp:document-name><jp:bibliog-in-ntc-pat-exam{s}>"
        f"<jp:drafting-date><jp:date>{date}</jp:date></jp:drafting-date>"
        "<jp:draft-person-group><jp:name>特許　太郎</jp:name><jp:staff-code>1234</jp:staff-code>"
        f"</jp:draft-person-group>{bibliography}"
        "<jp:addressed-to-person-group><jp:addressbook><jp:name>乙山</jp:name>"
        "</jp:addressbook></jp:addressed-to-person-group>"
        "<jp:article-group><jp:article>第29条第2項</jp:article><jp:article>第36条</jp:article>"
        f"</jp:article-group></jp:bibliog-in-ntc-pat-exam{s}>{content}"
        "<jp:footer-article><jp:administrative-appeal-sentence><p>教示文</p>"
        "</jp:administrative-appeal-sentence><jp:approval-column-article><jp:staff1-group>"
        "<jp:official-title>部長</jp:official-title><jp:name>決裁者</jp:name></jp:staff1-group>"
        f"</jp:approval-column-article></jp:footer-article></jp:{body_tag}{s}></jp:notice-pat-exam{s}>"
    )


REFUSAL_CONTENT = (
    '<jp:reconsideration-before-appeal jp:true-or-false="false"/>'
    '<jp:conclusion-part-article><p num="">この出願は拒絶をすべきものである。</p>'
    "</jp:conclusion-part-article><jp:drafting-body><jp:heading>理由</jp:heading>"
    '<p num="">１．引用文献①<br/>２．<img file="a.tif" he="1" wi="1" img-format="tif"/></p>'
    "</jp:drafting-body>"
)
GRANT_CONTENT = (
    '<jp:reconsideration-before-appeal jp:true-or-false="true"/><jp:conclusion-part-article>'
    "<p>特許をすべきものと認める。</p></jp:conclusion-part-article><jp:drafting-body/>"
)
GRANT_DECISION = (
    "<jp:final-decision-group{s}><jp:kind-of-application>通常</jp:kind-of-application>"
    '<jp:exist-of-reference-doc jp:true-or-false="true"/>'
    '<jp:patent-law-section30 jp:true-or-false="false"/>'
    '<jp:change-flag-invention-title jp:true-or-false="false"/><jp:deposit-article/>'
    "<jp:parent-application-article><jp:application-reference><jp:document-id>"
    "<jp:doc-number>2001000001</jp:doc-number><jp:date>20010101</jp:date></jp:document-id>"
    "</jp:application-reference></jp:parent-application-article></jp:final-decision-group{s}>"
    "<jp:final-decision-memo{s}><jp:document-name>参考情報</jp:document-name>"
    "<jp:final-decision-bibliog{s}><jp:application-reference/></jp:final-decision-bibliog{s}>"
    "<jp:final-decision-body{s}><jp:fi-article><jp:fi>A63B 53/04</jp:fi><jp:fi>A63B 53/02</jp:fi>"
    "</jp:fi-article><jp:patent-reference-article><jp:patent-reference-group>"
    "<jp:document-number>特開2001-1</jp:document-number><jp:kind-of-document>JP,A</jp:kind-of-document>"
    "</jp:patent-reference-group></jp:patent-reference-article></jp:final-decision-body{s}>"
    "</jp:final-decision-memo{s}>"
)
GRANT_BIBLIOGRAPHY = (
    "<invention-title>装置</invention-title><jp:number-of-claim>3</jp:number-of-claim>"
)


def grant(rn: bool) -> str:
    text = notice(
        "decision-of-registration-a01", "20090401", GRANT_CONTENT, rn=rn, bibliography=GRANT_BIBLIOGRAPHY
    )
    end = f"</jp:decision-of-registration-a01{'-rn' if rn else ''}>"
    return text.replace(end, GRANT_DECISION.replace("{s}", "-rn" if rn else "") + end)


def make_zip(rn: bool = False) -> bytes:
    files = {
        "06109626962": grant(rn),
        "06108061091": notice("notice-of-rejection-a131", "20080201", REFUSAL_CONTENT, rn=rn),
        "06108649980": notice("declining-the-amendment-a191", "20080901", REFUSAL_CONTENT, rn=rn),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for number, text in files.items():
            archive.writestr(f"{ROOT}/{number}-jpntce.xml", text.encode("cp932"))
        archive.writestr(f"{ROOT}/a.tif", b"II")
    return buffer.getvalue()


@pytest.mark.parametrize("rn", [False, True], ids=["ver1.0", "ver1.1"])
def test_both_tag_versions_give_same_result(rn: bool) -> None:
    documents, warnings = parse_document_zip(make_zip(rn))
    assert warnings == []
    assert [(d.document_id, d.info["documentCode"]) for d in documents] == [
        ("06108061091", "A131"),
        ("06108649980", "A191"),
        ("06109626962", "A01"),
    ]
    refusal, _, granted = documents
    assert refusal.info == {
        "document_id": "06108061091",
        "documentCode": "A131",
        "documentCode_name": "書類名131",
        "documentNumber": "06108061091",
        "draftingDate": "20080201",
        "examiner": "特許　太郎",
        "addressees": ["乙山"],
        "articles": ["第29条第2項", "第36条"],
        "reconsiderationBeforeAppeal": False,
        "textLength": len(refusal.text),
        "images": ["a.tif"],
    }
    assert refusal.text == (
        "この出願は拒絶をすべきものである。\n理由\n１．引用文献①\n２．［画像: a.tif］\n教示文"
    )
    assert granted.info["inventionTitle"] == "装置"
    assert granted.info["numberOfClaims"] == 3
    assert granted.info["reconsiderationBeforeAppeal"] is True
    assert granted.info["images"] == []
    assert granted.text == (
        "特許をすべきものと認める。\n教示文\n【出願種別】通常\n【参考文献】有\n【特許法第30条適用】無\n"
        "【発明の名称の変更】無\n【原出願】\n2001000001 20010101\n【参考情報】\n【FI】\nA63B 53/04\n"
        "A63B 53/02\n【参考特許文献】\n特開2001-1 JP,A"
    )


@pytest.fixture
def fetch(jpo_client, quota, settings, respx_mock, no_sleep):
    mock_token_endpoint(respx_mock)

    async def _fetch(**kwargs) -> dict:
        return await api.fetch_dispatched_documents(
            client=jpo_client,
            quota=quota,
            files_dir=settings.files_dir,
            application_number=NUMBER,
            **kwargs,
        )

    return _fetch


@pytest.mark.respx(assert_all_called=False)
async def test_list_then_text_uses_one_api_call(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(200, content=make_zip()))
    listing = await fetch()
    assert listing["api"] == api.API_NAME
    assert "発送書類が3件" in listing["message"]
    assert listing["data"]["documents"][0]["draftingDate_iso"] == "2008-02-01"
    detail = await fetch(document_id="06108061091")
    assert detail["source"] == "cache"
    assert "引用文献①" in detail["data"]["text"]
    assert route.call_count == 1


@pytest.mark.respx(assert_all_called=False)
async def test_no_document_108(fetch, respx_mock) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="108"))
    )
    result = await fetch()
    assert result["ok"] is True
    assert result["found"] is False
