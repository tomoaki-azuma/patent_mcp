"""特許分割出願情報取得API（divisional_app_info）。SPEC.md 3.9。

app_progress／app_progress_simpleとは異なり、発明の名称・出願人・書類一覧等は
含まない。原出願情報と分割出願群情報のみに特化したAPI（1日の上限も60回と少ない）。
"""

from __future__ import annotations

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import (
    AllowExtra,
    DivisionalApplicationInformation,
    ParentApplicationInformation,
    add_date_iso,
    fetch_progress,
)

API_NAME = "divisional_app_info"


class DivisionalAppInfoData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.9 準拠）。"""

    applicationNumber: str = ""
    parentApplicationInformation: ParentApplicationInformation | None = None
    divisionalApplicationInformation: list[DivisionalApplicationInformation] = Field(
        default_factory=list
    )


def enrich_divisional_app_info_data(data: dict) -> dict:
    """SPEC.md 3.9の加工：日付に`*_iso`を併記するのみ。

    app_progress系と異なり、発明の名称・書類一覧等の元情報が無く要約する対象が
    ないため、`summary`は付けない。`erasureIdentifier`は意味が未確定のため変換しない
    （docs/DECISIONS.md参照）。
    """
    parent = data.get("parentApplicationInformation")
    if parent:
        add_date_iso(parent, "filingDate")

    for divisional in data.get("divisionalApplicationInformation", []):
        add_date_iso(divisional, "expireDate")
        add_date_iso(divisional, "disappearanceDate")

    return data


async def fetch_divisional_app_info(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_divisional_app_info` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="divisional_app_info",
        data_model=DivisionalAppInfoData,
        enrich=enrich_divisional_app_info_data,
        application_number=application_number,
        force_refresh=force_refresh,
    )
