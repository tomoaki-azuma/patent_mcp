"""document_codes.py（documentCodeマスタ、SQLite参照）のテスト。docs/DECISIONS.md参照。"""

from __future__ import annotations

from patent_mcp.document_codes import get_document_code_name


def test_get_document_code_name_known_values() -> None:
    """実データで確認済みの値（docs/DECISIONS.md参照）。"""
    assert get_document_code_name("A01") == "特許査定"
    assert get_document_code_name("A61") == "登録料納付"
    assert get_document_code_name("A621") == "出願審査請求書"
    assert get_document_code_name("A63") == "特許願"
    assert get_document_code_name("R100") == "特許料納付書"
    assert get_document_code_name("R150") == "特許証"
    assert get_document_code_name("R20") == "特許料納付書"
    assert get_document_code_name("R250") == "年金領収書、年金領収書（分納）"


def test_get_document_code_name_amended_document_types() -> None:
    """手続補正書の補正対象書類（コード表01640「補正対象」）。"""
    assert get_document_code_name("A6330") == "明細書"
    assert get_document_code_name("A6331") == "図面"
    assert get_document_code_name("A6332") == "要約書"
    assert get_document_code_name("A6333") == "特許請求の範囲"
    assert get_document_code_name("A6343") == "外国語特許請求の範囲"


def test_get_document_code_name_added_from_01640() -> None:
    assert get_document_code_name("A511") == "手続補完書"
    assert get_document_code_name("A8431") == "優先権証明書類請求（電子データ交換協定）"
    assert get_document_code_name("A917") == "回復理由書"
    assert get_document_code_name("AIB210") == "国際調査報告"
    assert get_document_code_name("AAP101") == "願書"
    assert get_document_code_name("AIBC31J") == "訂正／国際予備審査報告（日本語）"


def test_get_document_code_name_unknown_value_returns_none() -> None:
    assert get_document_code_name("ZZZZZZ") is None


def test_get_document_code_name_empty_or_none_returns_none() -> None:
    assert get_document_code_name("") is None
    assert get_document_code_name(None) is None
