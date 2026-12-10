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


def test_get_document_code_name_unknown_value_returns_none() -> None:
    assert get_document_code_name("ZZZZZZ") is None


def test_get_document_code_name_empty_or_none_returns_none() -> None:
    assert get_document_code_name("") is None
    assert get_document_code_name(None) is None
