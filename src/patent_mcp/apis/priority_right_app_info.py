"""特許優先基礎出願情報取得API（priority_right_app_info）。SPEC.md 3.10。

divisional_app_infoと同様、発明の名称・出願人・書類一覧等は含まない。
優先権基礎情報のみに特化したAPI（1日の上限も60回と少ない）。
"""

from __future__ import annotations

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, PriorityRightInformation, add_date_iso, fetch_progress

API_NAME = "priority_right_app_info"


class PriorityRightAppInfoData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.10 準拠）。"""

    applicationNumber: str = ""
    priorityRightInformation: list[PriorityRightInformation] = Field(default_factory=list)


def enrich_priority_right_app_info_data(data: dict) -> dict:
    """SPEC.md 3.10の加工：日付に`*_iso`を併記するのみ。

    divisional_app_infoと同様、要約する対象がないため`summary`は付けない。
    `nationalPriorityLawCd`は意味が未確定のため変換しない（docs/DECISIONS.md参照）。
    """
    for priority in data.get("priorityRightInformation", []):
        add_date_iso(priority, "parisPriorityDate")
        add_date_iso(priority, "nationalPriorityDate")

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
