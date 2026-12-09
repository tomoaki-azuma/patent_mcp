"""特許PCT出願の日本国内移行後の出願番号取得API（pct_national_phase_application_number）。

SPEC.md 3.14。case_number_referenceと同様、「種別」＋「案件番号」の2パラメータを
取るためURL形状が異なり、`_common.fetch_progress`は使わず専用の取得フローを実装する。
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
    normalize_international_application_number,
    normalize_international_publication_number,
)
from ..quota import QuotaExceededError, QuotaManager

API_NAME = "pct_national_phase_application_number"

_KIND_NORMALIZERS: dict[str, Callable[[str], NormalizedNumber]] = {
    "international_application": normalize_international_application_number,
    "international_publication": normalize_international_publication_number,
}


class PctNationalPhaseApplicationNumberData(BaseModel):
    """`result.data` の内容（SPEC.md 3.14 準拠）。"""

    model_config = ConfigDict(extra="allow")

    applicationNumber: str = ""


def _input_payload(kind: str, normalized: NormalizedNumber) -> dict:
    return {
        "kind": kind,
        "original": normalized.original,
        "normalized": normalized.normalized,
        "era_converted": normalized.era_converted,
    }


async def fetch_pct_national_phase_application_number(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    kind: str,
    case_number: str,
    force_refresh: bool = False,
) -> dict:
    """`get_pct_national_phase_application_number` MCPツールの実体。"""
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
                "（international_application／international_publicationのいずれかを指定してください）"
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
        API_NAME, f"pct_national_phase_application_number/{kind}/{normalized.normalized}"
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

    model = PctNationalPhaseApplicationNumberData.model_validate(result.data or {})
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
