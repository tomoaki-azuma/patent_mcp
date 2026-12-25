"""特許申請人氏名・名称取得API（applicant_attorney_cd）。SPEC.md 3.18。

申請人コードから、申請人（出願人・代理人）の氏名・名称を調べる。
"""

from __future__ import annotations

import re
import unicodedata

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._applicant_attorney import fetch_applicant_attorney, validation_error
from ._common import AllowExtra

API_NAME = "applicant_attorney_cd"


class ApplicantNameData(AllowExtra):
    applicantAttorneyName: str = ""


async def fetch_applicant_name(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    applicant_code: str,
    force_refresh: bool = False,
) -> dict:
    """`get_applicant_name` MCPツールの実体。"""
    code = unicodedata.normalize("NFKC", applicant_code).strip()
    if not re.fullmatch(r"[0-9]{9}", code):
        return validation_error(
            API_NAME, applicant_code, "申請人コードは9桁の数字で指定してください（例：718000266）。"
        )
    return await fetch_applicant_attorney(
        client=client,
        quota=quota,
        api_name=API_NAME,
        data_model=ApplicantNameData,
        original=applicant_code,
        normalized=code,
        warnings=[],
        not_found_message="申請人コードを確認してください。",
        force_refresh=force_refresh,
    )
