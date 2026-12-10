"""特許J-PlatPat固定アドレス取得API（jpp_fixed_address）。SPEC.md 3.13。

これまでのAPIの中で最も単純な構造で、出願番号からJ-PlatPat上の該当案件ページの
固定URLを1つ返すだけ（1日の上限は400回）。日付・コード値を含まないため加工は不要。
"""

from __future__ import annotations

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, fetch_progress

API_NAME = "jpp_fixed_address"


class JppFixedAddressData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.13 準拠）。"""

    URL: str = ""


def enrich_jpp_fixed_address_data(data: dict) -> dict:
    """SPEC.md 3.13の加工：日付・コード値が無いため何もしない。"""
    return data


async def fetch_jpp_fixed_address(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_jpp_fixed_address` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="jpp_fixed_address",
        data_model=JppFixedAddressData,
        enrich=enrich_jpp_fixed_address_data,
        application_number=application_number,
        force_refresh=force_refresh,
        suggest_jpp_fixed_address=False,
    )
