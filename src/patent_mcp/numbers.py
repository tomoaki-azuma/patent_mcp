"""各種番号の正規化・和暦→西暦変換・バリデーション（SPEC.md 4章）。

ここでの処理は特許庁APIを呼ばないため、アクセス回数を消費しない。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")

_FORBIDDEN_CHARS = ("\t", ",", ":", "|")
_HYPHEN_VARIANTS = "‐－ー―‑–—−"  # noqa: RUF001 (全角・類似ハイフンを統一する対象文字)

_NON_PATENT_PREFIXES = {
    "実願": "実用新案登録出願",
    "意願": "意匠登録出願",
}

# 元号トークンは長いものを先に判定する（「令和」を「令」より先に見る等）
_ERA_OFFSETS: list[tuple[str, int]] = [
    ("令和", 2018),
    ("平成", 1988),
    ("昭和", 1925),
    ("令", 2018),
    ("平", 1988),
    ("昭", 1925),
    ("R", 2018),
    ("H", 1988),
    ("S", 1925),
]
_ERA_NAMES = {1925: "昭和", 1988: "平成", 2018: "令和"}

_PUBLICATION_PREFIXES = {
    "特開": "02",
    "特表": "03",
    "再表": "04",
}


class NumberValidationError(ValueError):
    """番号の形式・範囲が不正な場合の例外。API を呼ぶ前に検出される。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class NormalizedNumber:
    original: str
    normalized: str
    number_type: str
    era_converted: bool = False
    warnings: list[str] = field(default_factory=list)


def _current_year() -> int:
    return datetime.now(JST).year


def _preprocess(raw: str) -> str:
    s = unicodedata.normalize("NFKC", raw)
    s = s.strip()
    # 内部の「空白（スペース）」のみを削除する。タブは禁止文字として
    # 後続のチェックで検出する必要があるため、ここでは取り除かない。
    s = re.sub(r" +", "", s)
    for ch in _FORBIDDEN_CHARS:
        if ch in s:
            raise NumberValidationError(
                "「タブ文字、,、:、|」の文字は利用できません。"
            )
    for ch in _HYPHEN_VARIANTS:
        s = s.replace(ch, "-")
    return s


def _check_non_patent_prefix(s: str) -> None:
    for prefix, label in _NON_PATENT_PREFIXES.items():
        if s.startswith(prefix):
            raise NumberValidationError(
                f"特許出願番号ではありません（{label}の番号と判定しました）：{s}"
            )


def _validate_western_year(year: int, raw: str) -> None:
    current = _current_year()
    if not (1950 <= year <= current):
        raise NumberValidationError(
            f"出願番号の西暦年が範囲外です（1950〜{current}年）：{raw}"
        )


def _validate_era_year(era_offset: int, era_year: int, raw: str) -> None:
    if era_offset == 2018:
        lo, hi = 1, _current_year() - era_offset
    elif era_offset == 1988:
        lo, hi = 1, 31
    else:
        lo, hi = 1, 64
    if not (lo <= era_year <= hi):
        raise NumberValidationError(
            f"{_ERA_NAMES[era_offset]}の年が範囲外です（{lo}〜{hi}）：{raw}"
        )


def _match_era_token(s: str) -> tuple[str, int] | None:
    for token, offset in _ERA_OFFSETS:
        if s.startswith(token):
            return token, offset
    return None


def _strip_seq_and_pad(seq_str: str, raw: str) -> str:
    if len(seq_str) > 6:
        raise NumberValidationError(
            f"通番は6桁以内の数字にしてください（7桁以上は不可）：{raw}"
        )
    return seq_str.zfill(6)


def normalize_application_number(raw: str) -> NormalizedNumber:
    """出願番号 → 10桁（西暦4桁＋通番6桁）。SPEC.md 4.2。"""
    s = _preprocess(raw)
    _check_non_patent_prefix(s)

    warnings: list[str] = []

    if s.startswith("特願"):
        s = s[len("特願") :]
    if s[:2].upper() == "JP":
        s = s[2:]

    if re.fullmatch(r"[0-9]{10}", s):
        year = int(s[:4])
        seq_str = s[4:]
        _validate_western_year(year, raw)
        return NormalizedNumber(raw, f"{year:04d}{seq_str}", "01", False, warnings)

    era = _match_era_token(s)
    if era is not None:
        token, offset = era
        rest = s[len(token) :]
        m = re.fullmatch(r"([0-9]{1,2})-([0-9]{1,8})", rest)
        if not m:
            raise NumberValidationError(f"出願番号の形式が不正です：{raw}")
        era_year = int(m.group(1))
        _validate_era_year(offset, era_year, raw)
        seq_str = _strip_seq_and_pad(m.group(2), raw)
        year = offset + era_year
        if offset == 1925:
            warnings.append(
                "昭和の番号は提供対象外（APIステータスコード111）になる可能性があります。"
            )
        return NormalizedNumber(raw, f"{year:04d}{seq_str}", "01", True, warnings)

    m = re.fullmatch(r"([0-9]{4})-([0-9]{1,8})", s)
    if not m:
        raise NumberValidationError(f"出願番号の形式が不正です：{raw}")
    year = int(m.group(1))
    _validate_western_year(year, raw)
    seq_str = _strip_seq_and_pad(m.group(2), raw)
    return NormalizedNumber(raw, f"{year:04d}{seq_str}", "01", False, warnings)


def normalize_publication_number(raw: str) -> NormalizedNumber:
    """公開番号・公表番号・再公表番号 → 10桁。SPEC.md 4.3。"""
    s = _preprocess(raw)
    warnings: list[str] = []
    number_type: str | None = None

    for prefix, ntype in _PUBLICATION_PREFIXES.items():
        if s.startswith(prefix):
            s = s[len(prefix) :]
            number_type = ntype
            break
    else:
        if s[:2].upper() == "JP":
            s = s[2:]
            number_type = "02"

    if number_type is None:
        raise NumberValidationError(f"公開番号・公表番号の形式が不正です：{raw}")

    # 末尾の種別記号（A, A1, B2 等）を除去
    s = re.sub(r"[A-Za-z][0-9]?$", "", s)

    era = _match_era_token(s)
    if era is not None:
        token, offset = era
        rest = s[len(token) :]
        m = re.fullmatch(r"([0-9]{1,2})-([0-9]{1,8})", rest)
        if not m:
            raise NumberValidationError(f"公開番号・公表番号の形式が不正です：{raw}")
        era_year = int(m.group(1))
        _validate_era_year(offset, era_year, raw)
        seq_str = _strip_seq_and_pad(m.group(2), raw)
        year = offset + era_year
        if offset == 1925:
            warnings.append("昭和の番号は提供対象外になる可能性があります。")
        return NormalizedNumber(raw, f"{year:04d}{seq_str}", number_type, True, warnings)

    m = re.fullmatch(r"([0-9]{4})-?([0-9]{1,8})", s)
    if not m:
        raise NumberValidationError(f"公開番号・公表番号の形式が不正です：{raw}")
    year = int(m.group(1))
    _validate_western_year(year, raw)
    seq_str = _strip_seq_and_pad(m.group(2), raw)
    return NormalizedNumber(raw, f"{year:04d}{seq_str}", number_type, False, warnings)


def normalize_registration_number(raw: str) -> NormalizedNumber:
    """登録番号 → 7桁（左ゼロ埋め）。SPEC.md 4.3.1。コード表01680。"""
    s = _preprocess(raw)
    if s[:2].upper() == "JP":
        s = s[2:]
    s = s.replace("特許第", "").replace("特許", "").replace("号", "")
    s = re.sub(r"[A-Za-z][0-9]?$", "", s)
    if not re.fullmatch(r"[0-9]{1,7}", s):
        raise NumberValidationError(f"登録番号の形式が不正です：{raw}")
    return NormalizedNumber(raw, s.zfill(7), "06", False, [])


def _expand_2digit_year(yy: int) -> int:
    return 1900 + yy if yy >= 50 else 2000 + yy


def normalize_international_application_number(raw: str) -> NormalizedNumber:
    """国際出願番号 → 国コード2文字＋10桁。SPEC.md 4.4。Phase1は関数と単体テストまで。"""
    s = _preprocess(raw)

    m = re.fullmatch(r"PCT/([A-Za-z]{2})(\d{2,4})/(\d{1,6})", s, re.IGNORECASE)
    if m is None:
        m2 = re.fullmatch(r"([A-Za-z]{2})(\d{10})", s, re.IGNORECASE)
        if m2 is not None:
            return NormalizedNumber(
                raw, f"{m2.group(1).upper()}{m2.group(2)}", "10", False, []
            )
        raise NumberValidationError(f"国際出願番号の形式が不正です：{raw}")

    country = m.group(1).upper()
    year_part = m.group(2)
    seq_part = m.group(3)

    if len(year_part) == 4:
        year = int(year_part)
        _validate_western_year(year, raw)
    elif len(year_part) == 2:
        year = _expand_2digit_year(int(year_part))
    else:
        raise NumberValidationError(f"国際出願番号の年の桁数が不正です：{raw}")

    seq_str = _strip_seq_and_pad(seq_part, raw)
    return NormalizedNumber(raw, f"{country}{year:04d}{seq_str}", "10", False, [])


def normalize_international_publication_number(raw: str) -> NormalizedNumber:
    """国際公開番号 → WO＋10桁。SPEC.md 4.4。Phase1は関数と単体テストまで。"""
    s = _preprocess(raw)

    m = re.fullmatch(r"WO(\d{2,4})/?(\d{1,6})([A-Za-z]\d?)?", s, re.IGNORECASE)
    if m is None:
        raise NumberValidationError(f"国際公開番号の形式が不正です：{raw}")

    year_part = m.group(1)
    seq_part = m.group(2)

    if len(year_part) == 4:
        year = int(year_part)
        _validate_western_year(year, raw)
    elif len(year_part) == 2:
        year = _expand_2digit_year(int(year_part))
    else:
        raise NumberValidationError(f"国際公開番号の年の桁数が不正です：{raw}")

    seq_str = _strip_seq_and_pad(seq_part, raw)
    return NormalizedNumber(raw, f"WO{year:04d}{seq_str}", "11", False, [])


_KIND_FUNCS = {
    "application": normalize_application_number,
    "publication": normalize_publication_number,
    "international_application": normalize_international_application_number,
    "international_publication": normalize_international_publication_number,
    "registration": normalize_registration_number,
}


def normalize_number(raw: str, kind: str = "auto") -> NormalizedNumber:
    """`normalize_patent_number` MCPツールの実体。SPEC.md 7.2。"""
    if kind != "auto":
        func = _KIND_FUNCS.get(kind)
        if func is None:
            raise NumberValidationError(f"不明な kind です：{kind}")
        return func(raw)

    for func in _KIND_FUNCS.values():
        try:
            return func(raw)
        except NumberValidationError:
            continue
    raise NumberValidationError(f"番号の種別を自動判定できませんでした：{raw}")
