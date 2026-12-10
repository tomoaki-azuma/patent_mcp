"""numbers.py のテスト。SPEC.md 4章の表を全てケース化する。"""

from __future__ import annotations

import pytest

from patent_mcp.numbers import (
    NumberValidationError,
    normalize_application_number,
    normalize_international_application_number,
    normalize_international_publication_number,
    normalize_number,
    normalize_publication_number,
    normalize_registration_number,
)

# --- 4.2 出願番号 ---

APPLICATION_CASES = [
    ("2020008423", "2020008423"),
    ("2020-008423", "2020008423"),
    ("特願2020-008423", "2020008423"),
    ("特願2020-8423", "2020008423"),
    ("特願平10-123456", "1998123456"),
    ("平10-123456", "1998123456"),
    ("特願H10-123456", "1998123456"),
    ("特願昭63-12345", "1988012345"),
    ("S63-012345", "1988012345"),
    ("JP2020-008423", "2020008423"),
    ("JP2020008423", "2020008423"),
]


@pytest.mark.parametrize("raw,expected", APPLICATION_CASES)
def test_application_number_table(raw: str, expected: str) -> None:
    result = normalize_application_number(raw)
    assert result.normalized == expected
    assert result.number_type == "01"
    assert result.original == raw


def test_application_number_reiwa() -> None:
    result = normalize_application_number("特願令2-012345")
    assert result.normalized == "2020012345"
    assert result.era_converted is True


def test_application_number_zenkaku_to_hankaku() -> None:
    # 全角数字・全角ハイフンの揺れを吸収する
    result = normalize_application_number("特願２０２０－００８４２３")
    assert result.normalized == "2020008423"


def test_application_number_showa_warns() -> None:
    result = normalize_application_number("特願昭63-12345")
    assert any("昭和" in w for w in result.warnings)


def test_application_number_forbidden_char() -> None:
    with pytest.raises(NumberValidationError, match="タブ文字"):
        normalize_application_number("2020\t008423")
    with pytest.raises(NumberValidationError, match="タブ文字"):
        normalize_application_number("2020,008423")


def test_application_number_non_patent_prefix() -> None:
    with pytest.raises(NumberValidationError, match="特許出願番号ではありません"):
        normalize_application_number("実願2020-008423")
    with pytest.raises(NumberValidationError, match="特許出願番号ではありません"):
        normalize_application_number("意願2020-008423")


def test_application_number_sequence_too_long() -> None:
    with pytest.raises(NumberValidationError, match="6桁"):
        normalize_application_number("2020-12345678")


def test_application_number_invalid_format() -> None:
    with pytest.raises(NumberValidationError):
        normalize_application_number("abcdefghij")


def test_application_number_western_year_out_of_range() -> None:
    with pytest.raises(NumberValidationError, match="範囲外"):
        normalize_application_number("1900-000001")
    with pytest.raises(NumberValidationError, match="範囲外"):
        normalize_application_number("2999-000001")


def test_application_number_era_year_out_of_range() -> None:
    with pytest.raises(NumberValidationError, match="範囲外"):
        normalize_application_number("平32-000001")  # 平成は1〜31
    with pytest.raises(NumberValidationError, match="範囲外"):
        normalize_application_number("昭65-000001")  # 昭和は1〜64


# --- 4.3 公開番号・公表番号 ---

PUBLICATION_CASES = [
    ("特開2005-123456", "02", "2005123456"),
    ("JP2005-123456A", "02", "2005123456"),
    ("特開平10-123456", "02", "1998123456"),
    ("特開昭63-012345", "02", "1988012345"),
    ("特表2020-123456", "03", "2020123456"),
    ("特表平10-123456", "03", "1998123456"),
]


@pytest.mark.parametrize("raw,expected_type,expected", PUBLICATION_CASES)
def test_publication_number_table(raw: str, expected_type: str, expected: str) -> None:
    result = normalize_publication_number(raw)
    assert result.normalized == expected
    assert result.number_type == expected_type


def test_publication_number_saihyo() -> None:
    result = normalize_publication_number("再表2020-123456")
    assert result.number_type == "04"
    assert result.normalized == "2020123456"


# --- 4.3.1 登録番号 ---

REGISTRATION_CASES = [
    ("特許第6036291号", "6036291"),
    ("特許6036291", "6036291"),
    ("JP6036291B2", "6036291"),
    ("特許第123号", "0000123"),
]


@pytest.mark.parametrize("raw,expected", REGISTRATION_CASES)
def test_registration_number_table(raw: str, expected: str) -> None:
    result = normalize_registration_number(raw)
    assert result.normalized == expected
    assert result.number_type == "06"


# --- 4.4 国際出願番号・国際公開番号 ---

INTERNATIONAL_APPLICATION_CASES = [
    ("PCT/JP2020/012345", "JP2020012345"),
    ("PCT/JP2020/12345", "JP2020012345"),
    ("PCT/JP20/12345", "JP2020012345"),
    ("PCT/US2019/054321", "US2019054321"),
]


@pytest.mark.parametrize("raw,expected", INTERNATIONAL_APPLICATION_CASES)
def test_international_application_number_table(raw: str, expected: str) -> None:
    result = normalize_international_application_number(raw)
    assert result.normalized == expected
    assert result.number_type == "10"


INTERNATIONAL_PUBLICATION_CASES = [
    ("WO2020/123456", "WO2020123456"),
    ("WO 2020/123456 A1", "WO2020123456"),
    ("WO2020123456", "WO2020123456"),
    ("WO02/12345", "WO2002012345"),
]


@pytest.mark.parametrize("raw,expected", INTERNATIONAL_PUBLICATION_CASES)
def test_international_publication_number_table(raw: str, expected: str) -> None:
    result = normalize_international_publication_number(raw)
    assert result.normalized == expected
    assert result.number_type == "11"


def test_international_number_seq_overflow() -> None:
    with pytest.raises(NumberValidationError):
        normalize_international_application_number("PCT/JP2020/12345678")


# --- auto判定 ---


def test_normalize_number_auto_application() -> None:
    result = normalize_number("特願2020-008423", kind="auto")
    assert result.number_type == "01"


def test_normalize_number_auto_publication() -> None:
    result = normalize_number("特開2005-123456", kind="auto")
    assert result.number_type == "02"


def test_normalize_number_auto_unrecognized() -> None:
    with pytest.raises(NumberValidationError, match="自動判定できませんでした"):
        normalize_number("なんでもない文字列", kind="auto")


def test_normalize_number_explicit_kind() -> None:
    result = normalize_number("2020008423", kind="application")
    assert result.normalized == "2020008423"


def test_normalize_number_unknown_kind() -> None:
    with pytest.raises(NumberValidationError, match="不明な kind"):
        normalize_number("2020008423", kind="not_a_kind")


def test_normalize_number_registration_kind() -> None:
    result = normalize_number("特許第6036291号", kind="registration")
    assert result.normalized == "6036291"
    assert result.number_type == "06"
