"""特許番号参照API（case_number_reference）。SPEC.md 3.11。

出願番号・公開/公表番号・登録番号のいずれか1つ（「種別」＋「案件番号」）を指定すると、
同じ案件の他の番号種別を相互参照できるAPI。他のAPI（app_progress等）とはURL形状
（出願番号1件ではなく、種別＋案件番号の2パラメータ）が異なるため、
`_common.fetch_progress`は使わず、専用の取得フローをここに実装する。
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, ConfigDict

from ._common import build_reference_success_payload, now_iso, quota_block_from_status
from ..client import JpoApiClient
from ..errors import api_status_info
from ..numbers import (
    NormalizedNumber,
    NumberValidationError,
    normalize_application_number,
    normalize_publication_number,
    normalize_registration_number,
)
from ..quota import QuotaExceededError, QuotaManager

API_NAME = "case_number_reference"

_KIND_NORMALIZERS: dict[str, Callable[[str], NormalizedNumber]] = {
    "application": normalize_application_number,
    "publication": normalize_publication_number,
    "registration": normalize_registration_number,
}


class CaseNumberReferenceData(BaseModel):
    """`result.data` の内容（SPEC.md 3.11 準拠）。"""

    model_config = ConfigDict(extra="allow")

    applicationNumber: str = ""
    publicationNumber: str = ""
    nationalPublicationNumber: str = ""
    registrationNumber: str = ""
    internationalPublicationNumber: str = ""


def _input_payload(kind: str, normalized: NormalizedNumber) -> dict:
    return {
        "kind": kind,
        "original": normalized.original,
        "normalized": normalized.normalized,
        "era_converted": normalized.era_converted,
    }


async def fetch_case_number_reference(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    kind: str,
    case_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_case_number_reference` MCPツールの実体。"""
    normalizer = _KIND_NORMALIZERS.get(kind)
    if normalizer is None:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": {"kind": kind, "original": case_number, "normalized": None},
            "data": None,
            "quota": None,
            "source": None,
            "fetched_at": now_iso(),
            "warnings": [],
            "message": (
                f"不明な種別です：{kind}"
                "（application／publication／registrationのいずれかを指定してください）"
            ),
            "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
            "jplatpat_url": None,
        }

    try:
        normalized = normalizer(case_number)
    except NumberValidationError as exc:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": {"kind": kind, "original": case_number, "normalized": None},
            "data": None,
            "quota": None,
            "source": None,
            "fetched_at": now_iso(),
            "warnings": [],
            "message": exc.message,
            "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
            "jplatpat_url": None,
        }

    warnings = list(normalized.warnings)
    input_payload = _input_payload(kind, normalized)
    # 種別が違えば同じ番号文字列でも別案件になりうるため、キャッシュキーに種別を含める
    cache_key = f"{kind}:{normalized.normalized}"

    if not force_refresh:
        cached = await quota.get_cache(API_NAME, cache_key)
        if cached is not None:
            cached_payload, fetched_at = cached
            raw_data = cached_payload.get("raw_data")
            if raw_data is not None:
                # 生データのみ復元し、message／jplatpat_urlは常に現在のロジックで
                # 作り直す（docs/DECISIONS.md参照）。
                quota_block = cached_payload.get("quota") or await quota_block_from_status(
                    quota, API_NAME, None
                )
                return build_reference_success_payload(
                    api_name=API_NAME,
                    input_payload=input_payload,
                    data=raw_data,
                    quota_block=quota_block,
                    source="cache",
                    fetched_at=fetched_at,
                    warnings=warnings,
                )
            # raw_dataを持たない旧形式のキャッシュは無視し、APIを呼び直す。

    try:
        await quota.ensure_available(API_NAME)
    except QuotaExceededError as exc:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": input_payload,
            "data": None,
            "quota": {"remaining": 0, "daily_limit": exc.daily_limit, "warning": None},
            "source": None,
            "fetched_at": now_iso(),
            "warnings": warnings,
            "message": str(exc),
            "error": {"http_status": None, "api_status_code": "203", "kind": "quota_exceeded"},
            "jplatpat_url": None,
        }

    result = await client.get_json(
        API_NAME, f"case_number_reference/{kind}/{normalized.normalized}"
    )
    quota_block = await quota_block_from_status(quota, API_NAME, result.remain_access_count)

    if not result.ok:
        return {
            "ok": False,
            "found": False,
            "api": API_NAME,
            "input": input_payload,
            "data": None,
            "quota": quota_block,
            "source": "api",
            "fetched_at": now_iso(),
            "warnings": warnings + result.warnings,
            "message": result.error.message if result.error else "不明なエラーです。",
            "error": result.error.to_dict() if result.error else None,
            "jplatpat_url": None,
        }

    if not result.found:
        info = api_status_info(result.status_code or "107")
        return {
            "ok": True,
            "found": False,
            "api": API_NAME,
            "input": input_payload,
            "data": None,
            "quota": quota_block,
            "source": "api",
            "fetched_at": now_iso(),
            "warnings": warnings,
            "message": info.message or "該当するデータがありません。",
            "jplatpat_url": None,
        }

    model = CaseNumberReferenceData.model_validate(result.data or {})
    data = model.model_dump()

    payload = build_reference_success_payload(
        api_name=API_NAME,
        input_payload=input_payload,
        data=data,
        quota_block=quota_block,
        source="api",
        fetched_at=now_iso(),
        warnings=warnings,
    )

    await quota.set_cache(API_NAME, cache_key, {"raw_data": data, "quota": quota_block})
    return payload
