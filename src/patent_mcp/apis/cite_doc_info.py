"""特許引用文献情報取得API（cite_doc_info）。SPEC.md 3.12。

divisional_app_info等と同様、発明の名称・出願人・書類一覧等は含まない。
引用された特許文献・非特許文献の情報のみに特化したAPI（1日の上限は100回）。

Swaggerスキーマ上は`patentDoc`／`nonPatentDoc`が単一オブジェクトだったが、
実API疎通確認（2026-12-09）で実際には**配列**であることが確認できた
（docs/DECISIONS.md 8章参照）。
"""

from __future__ import annotations

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, add_date_iso, fetch_progress

API_NAME = "cite_doc_info"


class PatentDocCitation(AllowExtra):
    draftDate: str = ""
    citationType: str = ""
    citationOrder: str = ""
    documentNumber: str = ""


class NonPatentDocCitation(AllowExtra):
    draftDate: str = ""
    citationType: str = ""
    citationOrder: str = ""
    documentType: str = ""
    authorName: str = ""
    paperTitle: str = ""
    publicationName: str = ""
    issueCountryCd: str = ""
    publisher: str = ""
    issueDate: str = ""
    issueDateType: str = ""
    issueNumber: str = ""
    citationPages: str = ""


class CiteDocInfoData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.12 準拠。実際には配列であることを確認済み）。"""

    applicationNumber: str = ""
    patentDoc: list[PatentDocCitation] = Field(default_factory=list)
    nonPatentDoc: list[NonPatentDocCitation] = Field(default_factory=list)


def enrich_cite_doc_info_data(data: dict) -> dict:
    """SPEC.md 3.12の加工：日付に`*_iso`を併記するのみ。

    `citationType`／`documentType`／`issueCountryCd`／`issueDateType`は、対応する
    コード表（07010/07060/07070/07080）を未入手のため変換しない（docs/DECISIONS.md参照）。
    divisional_app_info等と同様、要約する対象がないため`summary`は付けない。
    """
    for patent_doc in data.get("patentDoc", []):
        add_date_iso(patent_doc, "draftDate")

    for non_patent_doc in data.get("nonPatentDoc", []):
        add_date_iso(non_patent_doc, "draftDate")
        add_date_iso(non_patent_doc, "issueDate")

    return data


async def fetch_cite_doc_info(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_cite_doc_info` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="cite_doc_info",
        data_model=CiteDocInfoData,
        enrich=enrich_cite_doc_info_data,
        application_number=application_number,
        force_refresh=force_refresh,
    )
