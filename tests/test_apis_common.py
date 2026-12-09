"""apis/_common.py のJ-PlatPat固定URL生成ロジックのテスト。docs/DECISIONS.md 9章参照。"""

from __future__ import annotations

from patent_mcp.apis._common import (
    JPP_FIXED_ADDRESS_HINT,
    build_jplatpat_url,
    enrich_progress_data,
    jplatpat_hint,
)


def test_build_jplatpat_url_from_10digit_application_number() -> None:
    assert (
        build_jplatpat_url("2018045864")
        == "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-2018-045864/10/ja"
    )


def test_build_jplatpat_url_rejects_non_10digit_input() -> None:
    assert build_jplatpat_url("") is None
    assert build_jplatpat_url(None) is None
    assert build_jplatpat_url("12345") is None
    assert build_jplatpat_url("abcdefghij") is None


def test_jplatpat_hint_includes_url_when_available() -> None:
    hint = jplatpat_hint("2018045864")
    assert "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-2018-045864/10/ja" in hint


def test_jplatpat_hint_falls_back_when_no_application_number() -> None:
    assert jplatpat_hint(None) == JPP_FIXED_ADDRESS_HINT
    assert jplatpat_hint("") == JPP_FIXED_ADDRESS_HINT


def test_rights_status_says_extinguished_when_disappearance_date_present() -> None:
    """disappearanceDate（本権利消滅日）があれば「権利消滅」と言い切る。"""
    data = enrich_progress_data(
        {
            "erasureIdentifier": "01",
            "disappearanceDate": "20221122",
            "registrationNumber": "7545193",
        }
    )
    assert data["summary"]["rightsStatus"] == "権利消滅（2022-11-22）"


def test_rights_status_stays_tentative_when_only_erasure_identifier_present() -> None:
    """erasureIdentifierのみ（disappearanceDateが無い）場合は確定的に言い切らない。"""
    data = enrich_progress_data({"erasureIdentifier": "01", "registrationNumber": "7545193"})
    assert "可能性があります" in data["summary"]["rightsStatus"]


def test_rights_status_registered_when_no_erasure_or_disappearance() -> None:
    data = enrich_progress_data({"registrationNumber": "7545193"})
    assert data["summary"]["rightsStatus"] == "登録済みです。"


def test_rights_status_registered_when_erasure_identifier_is_00() -> None:
    """erasureIdentifier="00"は「抹消なし」を意味する（特願2019-097535＝特許第6773840号
    「カラオケシステム」で実地確認済み。登録済み・2026年時点も年金納付済みの生きている
    特許でerasureIdentifier="00"だった。docs/DECISIONS.md参照）。"""
    data = enrich_progress_data(
        {"erasureIdentifier": "00", "registrationNumber": "6773840", "expireDate": "20390524"}
    )
    assert data["summary"]["rightsStatus"] == "存続期間満了日：20390524"


def test_rights_status_registered_when_erasure_identifier_absent() -> None:
    """erasureIdentifierキー自体が無い場合も「抹消なし」として扱う（Noneをfalsy扱い）。"""
    data = enrich_progress_data({"registrationNumber": "6773840"})
    assert data["summary"]["rightsStatus"] == "登録済みです。"
