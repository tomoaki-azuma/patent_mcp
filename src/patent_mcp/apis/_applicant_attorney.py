"""申請人コード・氏名を相互に調べる2つのAPIで共有する処理（SPEC.md 3.18, 3.19）。

出願番号を引数に取らないため、`_common.fetch_progress` は使わない。特定の案件に
結び付かないので、`jplatpat_url` は常に None にする。
"""

from __future__ import annotations

from urllib.parse import quote

from pydantic import BaseModel

from ..client import JpoApiClient
from ..errors import api_status_info
from ..quota import QuotaExceededError, QuotaManager
from ._common import now_iso, quota_block_from_status


def _payload(api_name: str, input_payload: dict, **fields: object) -> dict:
    payload = {
        "ok": False,
        "found": False,
        "api": api_name,
        "input": input_payload,
        "data": None,
        "quota": None,
        "source": None,
        "fetched_at": now_iso(),
        "warnings": [],
        "message": "",
        "jplatpat_url": None,
    }
    payload.update(fields)
    return payload


def validation_error(api_name: str, original: str, message: str) -> dict:
    return _payload(
        api_name,
        {"original": original, "normalized": None},
        message=message,
        error={"http_status": None, "api_status_code": None, "kind": "validation"},
    )


async def fetch_applicant_attorney(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    api_name: str,
    data_model: type[BaseModel],
    original: str,
    normalized: str,
    warnings: list[str],
    not_found_message: str,
    force_refresh: bool,
) -> dict:
    """キャッシュ確認 → 上限チェック → API呼び出し → キャッシュ保存、の順で行う。"""
    input_payload = {"original": original, "normalized": normalized}

    def success(data: dict, quota_block: dict, source: str, fetched_at: str) -> dict:
        remaining = quota_block.get("remaining")
        message = "取得しました。"
        if remaining is not None:
            message += f"本日の残りアクセス回数：{remaining}回"
        return _payload(
            api_name,
            input_payload,
            ok=True,
            found=True,
            data=data,
            quota=quota_block,
            source=source,
            fetched_at=fetched_at,
            warnings=warnings,
            message=message,
        )

    if not force_refresh:
        cached = await quota.get_cache(api_name, normalized)
        if cached is not None:
            cached_payload, fetched_at = cached
            quota_block = cached_payload.get("quota") or await quota_block_from_status(
                quota, api_name, None
            )
            return success(cached_payload["raw_data"], quota_block, "cache", fetched_at)

    try:
        await quota.ensure_available(api_name)
    except QuotaExceededError as exc:
        return _payload(
            api_name,
            input_payload,
            quota={"remaining": 0, "daily_limit": exc.daily_limit, "warning": None},
            warnings=warnings,
            message=str(exc),
            error={"http_status": None, "api_status_code": "203", "kind": "quota_exceeded"},
        )

    # 名称には "/" や "?" 等も入りうるため、パスの区切りと解釈されないよう全て符号化する
    result = await client.get_json(api_name, f"{api_name}/{quote(normalized, safe='')}")
    quota_block = await quota_block_from_status(quota, api_name, result.remain_access_count)

    if not result.ok:
        return _payload(
            api_name,
            input_payload,
            quota=quota_block,
            source="api",
            warnings=warnings + result.warnings,
            message=result.error.message if result.error else "不明なエラーです。",
            error=result.error.to_dict() if result.error else None,
        )
    if not result.found:
        base = api_status_info(result.status_code or "107").message
        return _payload(
            api_name,
            input_payload,
            ok=True,
            quota=quota_block,
            source="api",
            warnings=warnings,
            message=f"{base}{not_found_message}",
        )

    data = data_model.model_validate(result.data or {}).model_dump()
    await quota.set_cache(api_name, normalized, {"raw_data": data, "quota": quota_block})
    return success(data, quota_block, "api", now_iso())
