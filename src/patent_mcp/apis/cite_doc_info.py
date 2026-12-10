"""特許引用文献情報取得API（cite_doc_info）。SPEC.md 3.12。

divisional_app_info等と同様、発明の名称・出願人・書類一覧等は含まない。
引用された特許文献・非特許文献の情報のみに特化したAPI（1日の上限は100回）。

Swaggerスキーマ上は`patentDoc`／`nonPatentDoc`が単一オブジェクトだったが、
実API疎通確認（2026-12-09）で実際には**配列**であることが確認できた
（docs/DECISIONS.md 8章参照）。
"""

from __future__ import annotations

from pydantic import Field

from .. import codes
from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, add_code_name, add_date_iso, fetch_progress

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
    """SPEC.md 3.12の加工：日付に`*_iso`を併記し、コード値に`*_name`を併記する。

    `citationType`（コード表07010）は出願番号JP2016182538、`documentType`（07060）／
    `issueCountryCd`（07070）／`issueDateType`（07080）は非特許文献を含む出願番号
    JP2025090552での実API確認（2026-12-09）で、いずれも実データと一致することを
    確認済み（docs/DECISIONS.md 14章参照）。未知の値は`code_name`がNoneを返すため
    `*_name`を付けないだけで、元の値は変換せずそのまま残る。
    divisional_app_info等と同様、要約する対象がないため`summary`は付けない。
    """
    for patent_doc in data.get("patentDoc", []):
        add_date_iso(patent_doc, "draftDate")
        add_code_name(patent_doc, "citationType", codes.CITATION_TYPE)

    for non_patent_doc in data.get("nonPatentDoc", []):
        add_date_iso(non_patent_doc, "draftDate")
        add_date_iso(non_patent_doc, "issueDate")
        add_code_name(non_patent_doc, "citationType", codes.CITATION_TYPE)
        add_code_name(non_patent_doc, "documentType", codes.CITE_DOC_CLASSIFICATION)
        add_code_name(non_patent_doc, "issueCountryCd", codes.ISSUE_COUNTRY_CD)
        add_code_name(non_patent_doc, "issueDateType", codes.ISSUE_DATE_TYPE)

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
