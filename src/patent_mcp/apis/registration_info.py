"""特許登録情報取得API（registration_info）。SPEC.md 3.17。

登録後の権利の状態（権利者、存続期間満了日、年金の納付状況、抹消の有無等）を返す。
"""

from __future__ import annotations

from pydantic import Field

from .. import codes
from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import (
    AllowExtra,
    add_code_name,
    add_date_iso,
    build_rights_status,
    fetch_progress,
)

API_NAME = "registration_info"

_DATE_FIELDS = (
    "filingDate",
    "registrationDate",
    "decisionDate",
    "appealTrialDecisiondDate",
    "expireDate",
    "nextPensionPaymentDate",
    "disappearanceDate",
    "updateDate",
)


class RightPersonInformation(AllowExtra):
    rightPersonCd: str = ""
    rightPersonName: str = ""


class RegistrationInfoData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.17 準拠）。"""

    applicationNumber: str = ""
    filingDate: str = ""
    registrationNumber: str = ""
    registrationDate: str = ""
    decisionDate: str = ""
    # 綴りはAPIの定義どおり（Decisiond）
    appealTrialDecisiondDate: str = ""
    rightPersonInformation: list[RightPersonInformation] = Field(default_factory=list)
    inventionTitle: str = ""
    numberOfClaims: str = ""
    expireDate: str = ""
    nextPensionPaymentDate: str = ""
    lastPaymentYearly: str = ""
    erasureIdentifier: str = ""
    disappearanceDate: str = ""
    updateDate: str = ""


def enrich_registration_info_data(data: dict) -> dict:
    """SPEC.md 3.17の加工：`*_iso`・`*_name`を併記し、`summary.rightsStatus`を付ける。"""
    for field in _DATE_FIELDS:
        add_date_iso(data, field)
    add_code_name(data, "erasureIdentifier", codes.ERASURE_IDENTIFIER)
    data["summary"] = {"rightsStatus": build_rights_status(data)}
    return data


async def fetch_registration_info(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_registration_info` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="registration_info",
        data_model=RegistrationInfoData,
        enrich=enrich_registration_info_data,
        application_number=application_number,
        force_refresh=force_refresh,
    )
