"""特許申請書類取得APIのテスト。Zipは合成データで、実APIは呼ばない。"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import pytest
from freezegun import freeze_time

from patent_mcp.apis import _document_files
from patent_mcp.apis import app_doc_cont_opinion_amendment as api
from patent_mcp.apis._document_xml import parse_document_zip, parse_xml
from patent_mcp.quota import QuotaExceededError

from .conftest import BASE_URL, api_response_body, mock_token_endpoint

NUMBER = "2007035937"
URL = f"{BASE_URL}/{api.API_NAME}/{NUMBER}"
S3_URL = "https://example-bucket.s3.amazonaws.com/doc.zip?Signature=abc%3D"
OPINION_ID = "A53_50800695453"
AMENDMENT_ID = "A523_50800695455"
ROOT = f"docContOpinionAmendment_{NUMBER}"

HEAD = """
<jp:file-reference-id>REF1</jp:file-reference-id>
<jp:submission-date><jp:date>{date}</jp:date></jp:submission-date>
<jp:applicants><jp:applicant><jp:addressbook><jp:name>甲株式会社</jp:name>
<jp:address><jp:text>秘密の住所</jp:text></jp:address><jp:phone>03-0000-0000</jp:phone>
</jp:addressbook></jp:applicant></jp:applicants>
<jp:agents><jp:agent><jp:addressbook><jp:name>乙山</jp:name></jp:addressbook></jp:agent></jp:agents>
<jp:dispatch-number>123456</jp:dispatch-number>
"""
OPINION = (
    '<?xml version="1.0" encoding="Shift_JIS"?>\n<!DOCTYPE jp:pat-rspns SYSTEM "pat-rspn.dtd">\n'
    '<jp:pat-rspns lang="ja" xmlns:jp="http://www.jpo.go.jp"><jp:response-a53 jp:kind-of-law="patent">'
    "<jp:document-code>A153</jp:document-code>" + HEAD.format(date="20080401") +
    '<jp:opinion-contents-article><p num="">理由①～&alpha;について<br/>反論する。</p>\n'
    '  <p num="">式<img file="JPOXMLDOC01-appb-I000001.tif" he="1" wi="1" img-format="tif"/>'
    "と<new-tag>未知の語</new-tag></p></jp:opinion-contents-article>"
    "</jp:response-a53></jp:pat-rspns>"
)
AMENDMENT = (
    '<?xml version="1.0" encoding="Shift_JIS"?>\n'
    '<jp:pat-amnd lang="ja" xmlns:jp="http://www.jpo.go.jp"><jp:amendment-a523 jp:kind-of-law="patent">'
    "<jp:document-code>A1523</jp:document-code>" + HEAD.format(date="20080402") +
    '<jp:num-claim-increase-amendment jp:adopted-law="claim">2</jp:num-claim-increase-amendment>'
    '<jp:amendment-article><jp:amendment-group jp:serial-number="1">'
    "<jp:document-code>A16333</jp:document-code>"
    "<jp:item-of-amendment>全文</jp:item-of-amendment>"
    "<jp:way-of-amendment>3</jp:way-of-amendment>"
    '<jp:contents-of-amendment jp:kind-of-law="patent" jp:kind-of-document="claims"><claims><claim num="1"><claim-text>'
    "<u>H<sub>2</sub>Oを含む</u>装置。</claim-text></claim></claims></jp:contents-of-amendment>"
    "</jp:amendment-group></jp:amendment-article>"
    '<jp:charge-article><jp:payment><jp:account number="999999" account-type="x"/></jp:payment>'
    "</jp:charge-article></jp:amendment-a523></jp:pat-amnd>"
)


def make_zip(files: dict[str, bytes | str] | None = None) -> bytes:
    if files is None:
        files = {
            f"{ROOT}/{AMENDMENT_ID}/JPOXMLDOC01-jpbibl.xml": AMENDMENT,
            f"{ROOT}/{OPINION_ID}/JPOXMLDOC01-jpbibl.xml": OPINION,
            f"{ROOT}/{OPINION_ID}/JPOXMLDOC01-appb-I000001.tif": b"II",
        }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body.encode("cp932") if isinstance(body, str) else body)
    return buffer.getvalue()


def zip_response(content: bytes | None = None) -> httpx.Response:
    return httpx.Response(
        200, content=content or make_zip(), headers={"content-type": "application/zip"}
    )


@pytest.fixture
def fetch(jpo_client, quota, settings, respx_mock, no_sleep):
    mock_token_endpoint(respx_mock)

    async def _fetch(number: str = NUMBER, **kwargs) -> dict:
        return await api.fetch_application_documents(
            client=jpo_client,
            quota=quota,
            files_dir=settings.files_dir,
            application_number=number,
            **kwargs,
        )

    return _fetch


pytestmark = pytest.mark.respx(assert_all_called=False)


# --- 解析 ---


def test_parse_zip_lists_documents_in_date_order() -> None:
    documents, warnings = parse_document_zip(make_zip())
    assert warnings == []
    assert [d.document_id for d in documents] == [OPINION_ID, AMENDMENT_ID]
    opinion, amendment = (d.info for d in documents)
    assert opinion["documentCode"] == "A53"
    assert opinion["documentCode_name"] == "意見書"
    assert opinion["documentNumber"] == "50800695453"
    assert opinion["dispatchNumber"] == "123456"
    assert opinion["applicants"] == ["甲株式会社"]
    assert opinion["images"] == ["JPOXMLDOC01-appb-I000001.tif"]
    assert "amendments" not in opinion
    assert amendment["amendments"] == [
        {"document": "特許請求の範囲", "item": "全文", "way": "3", "way_name": "変更"}
    ]
    assert amendment["claimsIncrease"] == 2
    assert amendment["claimsDecrease"] is None


def test_opinion_text() -> None:
    documents, _ = parse_document_zip(make_zip())
    assert documents[0].text == (
        "理由①～αについて\n反論する。\n式［画像: JPOXMLDOC01-appb-I000001.tif］と未知の語"
    )


def test_amendment_text_keeps_underline_and_hides_private_data() -> None:
    documents, _ = parse_document_zip(make_zip())
    assert documents[1].text == (
        "【手続補正1】\n【補正対象書類名】特許請求の範囲\n【補正対象項目名】全文\n"
        "【補正方法】変更\n【補正の内容】\n【書類名】特許請求の範囲\n【請求項1】\n"
        "<u>H<sub>2</sub>Oを含む</u>装置。"
    )
    dumped = "".join(d.text + str(d.info) for d in documents)
    for secret in ("秘密の住所", "03-0000-0000", "999999"):
        assert secret not in dumped


def test_broken_document_does_not_hide_others() -> None:
    documents, warnings = parse_document_zip(
        make_zip({f"{OPINION_ID}/a.xml": OPINION, "A53_2/a.xml": "<broken>"})
    )
    assert [d.document_id for d in documents] == [OPINION_ID]
    assert "A53_2" in warnings[0]


def test_multiple_xml_in_one_folder_get_distinct_ids() -> None:
    documents, _ = parse_document_zip(make_zip({"A53_1/a.xml": OPINION, "A53_1/b.xml": OPINION}))
    assert [d.document_id for d in documents] == ["A53_1/a", "A53_1/b"]


def test_folder_code_may_contain_letters() -> None:
    documents, _ = parse_document_zip(make_zip({"AIB31B_123/a.xml": OPINION}))
    assert documents[0].info["documentCode"] == "AIB31B"
    assert documents[0].info["documentNumber"] == "123"


def test_parse_xml_undecodable_bytes_warns() -> None:
    root, warnings = parse_xml(b'<?xml version="1.0" encoding="Shift_JIS"?><a>x\x81</a>')
    assert (root.text or "").startswith("x")
    assert warnings


# --- 取得フロー ---


async def test_list_then_text_uses_one_api_call(fetch, respx_mock, quota) -> None:
    route = respx_mock.get(URL).mock(return_value=zip_response())

    listing = await fetch()
    assert listing["ok"] and listing["found"] and listing["source"] == "api"
    assert listing["data"]["documents"][0]["submissionDate_iso"] == "2008-04-01"
    assert listing["quota"] == {"remaining": 199, "daily_limit": 200, "warning": None}
    assert listing["jplatpat_url"].endswith("JP-2007-035937/10/ja")

    detail = await fetch(document_id=OPINION_ID)
    assert detail["source"] == "cache"
    assert "反論する" in detail["data"]["text"]
    assert detail["data"]["next_offset"] is None
    assert route.call_count == 1
    assert await quota.get_usage_today(api.API_NAME) == 1


async def test_text_paging(fetch, respx_mock, monkeypatch) -> None:
    respx_mock.get(URL).mock(return_value=zip_response())
    monkeypatch.setattr(_document_files, "TEXT_PAGE_CHARS", 10)
    full, offset = "", 0
    while offset is not None:
        page = await fetch(document_id=OPINION_ID, offset=offset)
        full += page["data"]["text"]
        offset = page["data"]["next_offset"]
    assert full == parse_document_zip(make_zip())[0][0].text

    out_of_range = await fetch(document_id=OPINION_ID, offset=10_000)
    assert out_of_range["ok"] is False
    assert out_of_range["error"]["kind"] == "validation"


async def test_unknown_document_id(fetch, respx_mock) -> None:
    respx_mock.get(URL).mock(return_value=zip_response())
    result = await fetch(document_id="../etc/passwd")
    assert result["ok"] is False
    assert result["error"]["kind"] == "validation"
    assert result["data"]["document_ids"] == [OPINION_ID, AMENDMENT_ID]


@pytest.mark.parametrize("damage", ["delete", "corrupt"])
async def test_refetches_when_saved_file_is_unusable(fetch, respx_mock, settings, damage) -> None:
    route = respx_mock.get(URL).mock(return_value=zip_response())
    await fetch()
    saved = Path(settings.files_dir) / api.API_NAME / f"{NUMBER}.zip"
    saved.unlink() if damage == "delete" else saved.write_bytes(b"broken")
    assert (await fetch())["source"] == "api"
    assert route.call_count == 2


async def test_force_refresh(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(return_value=zip_response())
    await fetch()
    await fetch(force_refresh=True)
    assert route.call_count == 2


@pytest.mark.parametrize("code", ["107", "108"])
async def test_no_data(fetch, respx_mock, code) -> None:
    respx_mock.get(URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code=code, remain="150"))
    )
    result = await fetch()
    assert result["ok"] is True
    assert result["found"] is False
    assert result["quota"]["remaining"] == 150


async def test_quota_exceeded_203_then_blocked_without_call(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(200, json=api_response_body(status_code="203", remain="0"))
    )
    assert (await fetch())["error"]["kind"] == "quota_exceeded"
    assert (await fetch())["error"]["kind"] == "quota_exceeded"
    assert route.call_count == 1


async def test_invalid_token_is_refreshed(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(
        side_effect=[
            httpx.Response(401, json=api_response_body(status_code="210", remain="")),
            zip_response(),
        ]
    )
    assert (await fetch())["ok"] is True
    assert route.call_count == 2


async def test_server_error_is_retried(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(
        return_value=httpx.Response(500, json=api_response_body(status_code="999", remain=""))
    )
    assert (await fetch())["error"]["http_status"] == 500
    assert route.call_count == 3


async def test_unexpected_body_is_error(fetch, respx_mock) -> None:
    respx_mock.get(URL).mock(return_value=httpx.Response(200, text="<html></html>"))
    assert (await fetch())["error"]["kind"] == "server_error"


async def test_truncated_zip_is_error_and_not_cached(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(return_value=zip_response(make_zip()[:60]))
    assert (await fetch())["error"]["kind"] == "server_error"
    await fetch()
    assert route.call_count == 2


async def test_validation_error_does_not_call_api(fetch, respx_mock) -> None:
    route = respx_mock.get(URL).mock(return_value=zip_response())
    result = await fetch("意願2020-001234")
    assert result["ok"] is False
    assert result["error"]["kind"] == "validation"
    assert route.call_count == 0


async def test_publication_number_is_converted(fetch, respx_mock) -> None:
    respx_mock.get(f"{BASE_URL}/case_number_reference/publication/2008123456").mock(
        return_value=httpx.Response(200, json=api_response_body(data={"applicationNumber": NUMBER}))
    )
    respx_mock.get(URL).mock(return_value=zip_response())
    result = await fetch("特開2008-123456")
    assert result["found"] is True
    assert result["input"]["normalized"] == NUMBER


# --- 10MB超（ダウンロードURL） ---


def large_response(url: str) -> httpx.Response:
    return httpx.Response(200, json=api_response_body(data={"URL": url}, remain="120"))


async def test_large_zip_downloaded_without_access_token(fetch, respx_mock, quota) -> None:
    respx_mock.get(URL).mock(return_value=large_response(S3_URL))
    download = respx_mock.get(S3_URL).mock(side_effect=[httpx.Response(503), zip_response()])
    result = await fetch()
    assert result["ok"] is True
    assert result["quota"]["remaining"] == 120
    assert download.call_count == 2
    assert all("authorization" not in call.request.headers for call in download.calls)
    assert await quota.get_usage_today(api.API_NAME) == 1


@pytest.mark.parametrize("url", ["http://a.s3.amazonaws.com/x.zip", "https://evil.example/x.zip", ""])
async def test_large_zip_untrusted_url_is_rejected(fetch, respx_mock, url) -> None:
    respx_mock.get(URL).mock(return_value=large_response(url))
    assert (await fetch())["error"]["kind"] == "server_error"


# --- 残回数の日次リセット ---


async def test_remote_remaining_expires_at_midnight_jst(quota) -> None:
    with freeze_time("2026-12-25T10:00:00+09:00"):
        await quota.set_remote_remaining(api.API_NAME, 0)
        with pytest.raises(QuotaExceededError):
            await quota.ensure_available(api.API_NAME)
    with freeze_time("2026-12-26T00:01:00+09:00"):
        assert (await quota.ensure_available(api.API_NAME)).remaining == 200


async def test_zip_success_decrements_remote_remaining(fetch, respx_mock, quota) -> None:
    respx_mock.get(URL).mock(return_value=zip_response())
    await quota.set_remote_remaining(api.API_NAME, 50)
    assert (await fetch())["quota"]["remaining"] == 49
