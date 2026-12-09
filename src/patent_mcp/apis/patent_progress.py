"""特許経過情報取得API（app_progress）。

- レスポンスモデル：SPEC.md 3.7 の項目定義に対応する Pydantic モデル。
  特許庁側の仕様変更で未知のキーが増えても例外にならないよう extra="allow" とする。
- 加工処理：SPEC.md 3.7「MCPツールの返却で行う加工」に対応する enrich 関数。
- `fetch_patent_progress`：正規化・キャッシュ・上限チェック・API呼び出し・加工を束ねる、
  `get_patent_progress` MCPツールの実体。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from .. import codes
from ..client import JpoApiClient
from ..errors import api_status_info
from ..numbers import NormalizedNumber, NumberValidationError, normalize_application_number
from ..quota import QuotaExceededError, QuotaManager

JST = ZoneInfo("Asia/Tokyo")
API_NAME = "app_progress"

# 応答データがこのサイズ（バイト）を超えたら警告を付ける（SPEC.md 7.4）
LARGE_RESPONSE_WARN_BYTES = 200_000


# --- レスポンスモデル（SPEC.md 3.7） ---


class _AllowExtra(BaseModel):
    model_config = ConfigDict(extra="allow")


class ApplicantAttorney(_AllowExtra):
    applicantAttorneyCd: str = ""
    repeatNumber: str = ""
    name: str = ""
    applicantAttorneyClass: str = ""


class PriorityRightInformation(_AllowExtra):
    parisPriorityApplicationNumber: str = ""
    parisPriorityDate: str = ""
    parisPriorityCountryCd: str = ""
    nationalPriorityLawCd: str = ""
    nationalPriorityApplicationNumber: str = ""
    nationalPriorityInternationalApplicationNumber: str = ""
    nationalPriorityDate: str = ""


class ParentApplicationInformation(_AllowExtra):
    parentApplicationNumber: str = ""
    filingDate: str = ""


class DivisionalApplicationInformation(_AllowExtra):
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


class DocumentListItem(_AllowExtra):
    legalDate: str = ""
    irirFlg: str = ""
    availabilityFlag: str = ""
    documentCode: str = ""
    documentDescription: str = ""
    documentNumber: str = ""
    versionNumber: str = ""
    documentSeparator: str = ""
    numberOfPages: str = ""
    sizeOfDocument: str = ""


class BibliographyInformation(_AllowExtra):
    numberType: str = ""
    number: str = ""
    documentList: list[DocumentListItem] = Field(default_factory=list)


class AppProgressData(_AllowExtra):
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


class AppProgressResult(_AllowExtra):
    """`result` オブジェクト（3.3 共通構造）。"""

    statusCode: str = ""
    errorMessage: str = ""
    remainAccessCount: str = ""
    data: AppProgressData = Field(default_factory=AppProgressData)


class AppProgressResponse(_AllowExtra):
    """app_progress API のレスポンス全体。"""

    result: AppProgressResult


# --- 加工処理（SPEC.md 3.7「MCPツールの返却で行う加工」） ---

_TOP_LEVEL_DATE_FIELDS = (
    "filingDate",
    "publicationDate",
    "registrationDate",
    "internationalPublicationDate",
    "expireDate",
    "disappearanceDate",
)


def _iso_date(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{8}", value):
        return f"{value[0:4]}-{value[4:6]}-{value[6:8]}"
    return None


def _add_date_iso(d: dict, field: str) -> None:
    iso = _iso_date(d.get(field))
    if iso:
        d[f"{field}_iso"] = iso


def _add_code_name(d: dict, field: str, table: dict[str, str]) -> None:
    value = d.get(field)
    if isinstance(value, str):
        name = codes.code_name(table, value)
        if name:
            d[f"{field}_name"] = name


def _build_rights_status(data: dict) -> str:
    if data.get("erasureIdentifier") or data.get("disappearanceDate"):
        return (
            "権利は消滅・抹消している可能性があります"
            "（erasureIdentifier／disappearanceDateを確認してください）。"
        )
    if data.get("expireDate"):
        return f"存続期間満了日：{data['expireDate']}"
    if data.get("registrationNumber"):
        return "登録済みです。"
    return "審査・手続中と見られます（詳細は書類一覧を確認してください）。"


def _build_summary(data: dict) -> dict:
    applicants = [
        att.get("name")
        for att in data.get("applicantAttorney", [])
        if att.get("applicantAttorneyClass") == "1" and att.get("name")
    ]

    latest_document: dict | None = None
    for bib in data.get("bibliographyInformation", []):
        for doc in bib.get("documentList", []):
            if latest_document is None or (doc.get("legalDate") or "") > (
                latest_document.get("legalDate") or ""
            ):
                latest_document = doc

    return {
        "inventionTitle": data.get("inventionTitle") or "",
        "applicants": applicants,
        "filingDate": data.get("filingDate") or "",
        "filingDate_iso": data.get("filingDate_iso"),
        "publicationNumber": data.get("publicationNumber") or "",
        "registrationNumber": data.get("registrationNumber") or "",
        "registrationDate": data.get("registrationDate") or "",
        "latestDocumentDescription": (latest_document or {}).get("documentDescription", ""),
        "latestDocumentDate": (latest_document or {}).get("legalDate", ""),
        "rightsStatus": _build_rights_status(data),
    }


def enrich_app_progress_data(model: AppProgressData) -> dict:
    """SPEC.md 3.7 の加工（*_iso／*_name併記、書類一覧の並べ替え、summary付与）を行う。

    `erasureIdentifier` と `nationalPriorityLawCd` は、コード表の意味が未確定
    （docs/DECISIONS.md 4章）のため変換しない。
    """
    data = model.model_dump()

    for field in _TOP_LEVEL_DATE_FIELDS:
        _add_date_iso(data, field)

    for attorney in data.get("applicantAttorney", []):
        _add_code_name(attorney, "applicantAttorneyClass", codes.APPLICANT_ATTORNEY_CLASS)

    for priority in data.get("priorityRightInformation", []):
        _add_date_iso(priority, "parisPriorityDate")
        _add_date_iso(priority, "nationalPriorityDate")

    parent = data.get("parentApplicationInformation")
    if parent:
        _add_date_iso(parent, "filingDate")

    for divisional in data.get("divisionalApplicationInformation", []):
        _add_date_iso(divisional, "expireDate")
        _add_date_iso(divisional, "disappearanceDate")

    for bibliography in data.get("bibliographyInformation", []):
        _add_code_name(bibliography, "numberType", codes.NUMBER_TYPE)
        documents = bibliography.get("documentList", [])
        for document in documents:
            _add_date_iso(document, "legalDate")
            _add_code_name(document, "irirFlg", codes.IB_DOCUMENT_FLAG)
            _add_code_name(document, "availabilityFlag", codes.DOCUMENT_EXISTENCE)
            _add_code_name(document, "documentSeparator", codes.DOCUMENT_SEPARATOR)
        documents.sort(key=lambda doc: doc.get("legalDate") or "")
        bibliography["documentList"] = documents

    data["summary"] = _build_summary(data)
    return data


# --- MCPツールの実体 ---


def _now_iso() -> str:
    return datetime.now(JST).isoformat()


def _input_payload(normalized: NormalizedNumber) -> dict:
    return {
        "original": normalized.original,
        "normalized": normalized.normalized,
        "era_converted": normalized.era_converted,
    }


async def _quota_block(quota: QuotaManager, remain_from_response: int | None) -> dict:
    status = await quota.get_status(API_NAME)
    remaining = remain_from_response if remain_from_response is not None else status.remaining
    return {
        "remaining": remaining,
        "daily_limit": status.daily_limit,
        "warning": status.warning,
    }


def _success_message(quota_block: dict) -> str:
    remaining = quota_block.get("remaining")
    if remaining is None:
        return "取得しました。"
    return f"取得しました。本日の残りアクセス回数：{remaining}回"


async def fetch_patent_progress(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    application_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_patent_progress` MCPツールの実体（SPEC.md 7.1）。"""
    try:
        normalized = normalize_application_number(application_number)
    except NumberValidationError as exc:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": {"original": application_number, "normalized": None, "era_converted": False},
            "data": None,
            "quota": None,
            "source": None,
            "fetched_at": _now_iso(),
            "warnings": [],
            "message": exc.message,
            "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
        }

    warnings = list(normalized.warnings)

    if not force_refresh:
        cached = await quota.get_cache(API_NAME, normalized.normalized)
        if cached is not None:
            cached_payload, fetched_at = cached
            payload = dict(cached_payload)
            payload["source"] = "cache"
            payload["fetched_at"] = fetched_at
            payload["input"] = _input_payload(normalized)
            payload["warnings"] = warnings + list(payload.get("warnings", []))
            return payload

    try:
        await quota.ensure_available(API_NAME)
    except QuotaExceededError as exc:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": _input_payload(normalized),
            "data": None,
            "quota": {"remaining": 0, "daily_limit": exc.daily_limit, "warning": None},
            "source": None,
            "fetched_at": _now_iso(),
            "warnings": warnings,
            "message": str(exc),
            "error": {"http_status": None, "api_status_code": "203", "kind": "quota_exceeded"},
        }

    result = await client.get_json(API_NAME, f"app_progress/{normalized.normalized}")
    quota_block = await _quota_block(quota, result.remain_access_count)

    if not result.ok:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": _input_payload(normalized),
            "data": None,
            "quota": quota_block,
            "source": "api",
            "fetched_at": _now_iso(),
            "warnings": warnings + result.warnings,
            "message": result.error.message if result.error else "不明なエラーです。",
            "error": result.error.to_dict() if result.error else None,
        }

    if not result.found:
        info = api_status_info(result.status_code or "107")
        return {
            "ok": True,
            "found": False,
            "api": API_NAME,
            "input": _input_payload(normalized),
            "data": None,
            "quota": quota_block,
            "source": "api",
            "fetched_at": _now_iso(),
            "warnings": warnings,
            "message": info.message or "該当するデータがありません。",
        }

    model = AppProgressData.model_validate(result.data or {})
    enriched = enrich_app_progress_data(model)

    size_bytes = len(json.dumps(enriched, ensure_ascii=False).encode("utf-8"))
    if size_bytes > LARGE_RESPONSE_WARN_BYTES:
        warnings.append(
            "レスポンスのデータサイズが大きいため、必要な項目に絞って確認することを推奨します。"
        )

    payload = {
        "ok": True,
        "found": True,
        "api": API_NAME,
        "input": _input_payload(normalized),
        "data": enriched,
        "quota": quota_block,
        "source": "api",
        "fetched_at": _now_iso(),
        "warnings": warnings,
        "message": _success_message(quota_block),
    }

    await quota.set_cache(API_NAME, normalized.normalized, payload)
    return payload
