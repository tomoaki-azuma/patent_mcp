"""特許経過情報取得API（app_progress）。SPEC.md 3.7。

レスポンスモデルは SPEC.md 3.7 の項目定義に対応する Pydantic モデル。
特許庁側の仕様変更で未知のキーが増えても例外にならないよう extra="allow" とする。
共通の加工処理・取得フローは `_common.py` を参照。
"""

from __future__ import annotations

from pydantic import Field

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import AllowExtra, ApplicantAttorney, BibliographyInformation, fetch_progress

API_NAME = "app_progress"


class PriorityRightInformation(AllowExtra):
    parisPriorityApplicationNumber: str = ""
    parisPriorityDate: str = ""
    parisPriorityCountryCd: str = ""
    nationalPriorityLawCd: str = ""
    nationalPriorityApplicationNumber: str = ""
    nationalPriorityInternationalApplicationNumber: str = ""
    nationalPriorityDate: str = ""


class ParentApplicationInformation(AllowExtra):
    parentApplicationNumber: str = ""
    filingDate: str = ""


class DivisionalApplicationInformation(AllowExtra):
    applicationNumber: str = ""
    publicationNumber: str = ""
    ADPublicationNumber: str = ""
    nationalPublicationNumber: str = ""
    ADNationalPublicationNumber: str = ""
    registrationNumber: str = ""
    internationalApplicationNumber: str = ""
    internationalPublicationNumber: str = ""
    erasureIdentifier: str = ""
    expireDate: str = ""
    disappearanceDate: str = ""
    divisionalGeneration: str = ""


class AppProgressData(AllowExtra):
    """`result.data` の内容（SPEC.md 3.7 準拠）。"""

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
    priorityRightInformation: list[PriorityRightInformation] = Field(default_factory=list)
    parentApplicationInformation: ParentApplicationInformation | None = None
    divisionalApplicationInformation: list[DivisionalApplicationInformation] = Field(
        default_factory=list
    )
    bibliographyInformation: list[BibliographyInformation] = Field(default_factory=list)


async def fetch_patent_progress(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_patent_progress` MCPツールの実体（SPEC.md 7.1）。"""
    return await fetch_progress(
        client=client,
        quota=quota,
        api_name=API_NAME,
        path_prefix="app_progress",
        data_model=AppProgressData,
        application_number=application_number,
        force_refresh=force_refresh,
    )
