"""シンプル版特許経過情報取得API（app_progress_simple）。SPEC.md 3.8。

app_progress（`patent_progress.py`）から優先権基礎情報・原出願情報・分割出願群情報を
除いたもの。それ以外の項目・加工処理・取得フローは共通（`_common.py`）。
"""

from __future__ import annotations

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import (
    AllowExtra,
    ApplicantAttorney,
    BibliographyInformation,
    enrich_progress_data,
    fetch_progress,
)

API_NAME = "app_progress_simple"


class AppProgressSimpleData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.8 準拠）。"""

    applicationNumber: str = ""
    inventionTitle: str = ""
    applicantAttorney: list[ApplicantAttorney] = Field(default_factory=list)
    filingDate: str = ""
    publicationNumber: str = ""
    ADPublicationNumber: str = ""
    nationalPublicationNumber: str = ""
    ADNationalPublicationNumber: str = ""
    publicationDate: str = ""
    registrationNumber: str = ""
    registrationDate: str = ""
    internationalApplicationNumber: str = ""
    internationalPublicationNumber: str = ""
    internationalPublicationDate: str = ""
    erasureIdentifier: str = ""
    expireDate: str = ""
    disappearanceDate: str = ""
    bibliographyInformation: list[BibliographyInformation] = Field(default_factory=list)


async def fetch_patent_progress_simple(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_patent_progress_simple` MCPツールの実体。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="app_progress_simple",
        data_model=AppProgressSimpleData,
        enrich=enrich_progress_data,
        application_number=application_number,
        force_refresh=force_refresh,
    )
