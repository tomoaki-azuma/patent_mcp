"""特許申請人コード取得API（applicant_attorney）。SPEC.md 3.19。

申請人（出願人・代理人）の氏名・名称から、完全一致で申請人コードを調べる。
"""

from __future__ import annotations

import re
import unicodedata

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._applicant_attorney import fetch_applicant_attorney, validation_error
from ._common import AllowExtra

API_NAME = "applicant_attorney"

#: 半角の英数字・記号・空白 → 全角
_TO_FULLWIDTH = {code: code + 0xFEE0 for code in range(0x21, 0x7F)} | {0x20: 0x3000}


class ApplicantCode(AllowExtra):
    applicantAttorneyCd: str = ""
    name: str = ""


class ApplicantCodeData(AllowExtra):
    applicantAttorney: list[ApplicantCode] = Field(default_factory=list)


def normalize_applicant_name(name: str) -> str:
    """特許庁の登録名に合わせ、半角文字（英数字・記号・空白・カナ）を全角にする。

    「（株）」と「株式会社」、旧字体と新字体のような表記の違いは直さない。
    """
    name = re.sub(
        "[\uff61-\uff9f]+", lambda m: unicodedata.normalize("NFKC", m[0]), name.strip()
    )
    return name.translate(_TO_FULLWIDTH)


async def fetch_applicant_code(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    applicant_name: str,
    force_refresh: bool = False,
) -> dict:
    """`get_applicant_code` MCPツールの実体。"""
    name = normalize_applicant_name(applicant_name)
    if not name or any(unicodedata.category(ch) == "Cc" for ch in name):
        return validation_error(
            API_NAME,
            applicant_name,
            "申請人の氏名・名称を指定してください（タブ・改行は使えません）。",
        )
    warnings = []
    if name != applicant_name.strip():
        warnings.append(f"半角文字を全角に変換し、「{name}」で検索しました。")
    return await fetch_applicant_attorney(
        client=client,
        quota=quota,
        api_name=API_NAME,
        data_model=ApplicantCodeData,
        original=applicant_name,
        normalized=name,
        warnings=warnings,
        not_found_message=(
            "完全一致で検索するため、「株式会社」の有無や位置、姓と名の間の空白など、"
            "特許庁に登録された表記どおりに指定してください。"
        ),
        force_refresh=force_refresh,
    )
