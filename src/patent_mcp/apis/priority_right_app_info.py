"""特許優先基礎出願情報取得API（priority_right_app_info）。SPEC.md 3.10。

divisional_app_infoと同様、発明の名称・出願人・書類一覧等は含まない。
優先権基礎情報のみに特化したAPI（1日の上限も60回と少ない）。
"""

from __future__ import annotations

from pydantic import Field

from .. import codes
from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, PriorityRightInformation, add_code_name, add_date_iso, fetch_progress

API_NAME = "priority_right_app_info"


class PriorityRightAppInfoData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.10 準拠）。"""

    applicationNumber: str = ""
    priorityRightInformation: list[PriorityRightInformation] = Field(default_factory=list)


def enrich_priority_right_app_info_data(data: dict) -> dict:
    """SPEC.md 3.10の加工：日付に`*_iso`、コード値に`*_name`を併記する。

    divisional_app_infoと同様、要約する対象がないため`summary`は付けない。
    `nationalPriorityLawCd`（コード表01290）はユーザー提供のマスタコード表PDFで
    入手済み（2026-12-09、docs/DECISIONS.md参照）。
    """
    for priority in data.get("priorityRightInformation", []):
        add_date_iso(priority, "parisPriorityDate")
        add_date_iso(priority, "nationalPriorityDate")
        add_code_name(priority, "nationalPriorityLawCd", codes.NATIONAL_PRIORITY_LAW_CD)

    return data


async def fetch_priority_right_app_info(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_priority_right_app_info` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="priority_right_app_info",
        data_model=PriorityRightAppInfoData,
        enrich=enrich_priority_right_app_info_data,
        application_number=application_number,
        force_refresh=force_refresh,
    )
