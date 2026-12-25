"""書類Zipを返すAPI（1-8〜1-10）で共有する取得・保存処理（SPEC.md 3.15, 6章）。

番号の正規化 → 保存済みZipの確認 → 上限チェック → API呼び出し → Zip保存、の順で行う。
保存するのは原本Zipだけで、解析結果はキャッシュしない（解析ロジックの変更が、取得済みの
案件にもすぐ反映されるようにするため。docs/DECISIONS.md 12・13章参照）。
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..client import JpoApiClient
from ..errors import ErrorKind, api_status_info
from ..numbers import NormalizedNumber
from ..quota import QuotaExceededError, QuotaManager
from ._common import (
    _input_payload,
    _resolve_application_number,
    build_jplatpat_url,
    now_iso,
    quota_block_from_status,
)
from ._document_xml import DocumentZipError, open_zip

logger = logging.getLogger(__name__)


@dataclass
class DocumentZip:
    api_name: str
    normalized: NormalizedNumber
    content: bytes
    quota_block: dict
    source: str
    fetched_at: str
    warnings: list[str]

    def payload(
        self,
        *,
        data: dict | None,
        message: str,
        warnings: list[str] | None = None,
        error: dict | None = None,
    ) -> dict:
        """全ツール共通の返却形式（SPEC.md 7.4）に整える。"""
        ok = error is None
        result = {
            "ok": ok,
            "found": ok,
            "api": self.api_name,
            "input": _input_payload(self.normalized),
            "data": data,
            "quota": self.quota_block,
            "source": self.source,
            "fetched_at": self.fetched_at,
            "warnings": self.warnings + (warnings or []),
            "message": message,
            "jplatpat_url": build_jplatpat_url(self.normalized.normalized) if ok else None,
        }
        if error is not None:
            result["error"] = error
        return result


def _read_file(path: Path) -> bytes | None:
    """保存済みZipを読む。無い・壊れている場合はNone（取得し直す）。"""
    try:
        content = path.read_bytes()
        open_zip(content).close()
    except (OSError, DocumentZipError):
        return None
    return content


def _write_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


async def fetch_document_zip(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    files_dir: str,
    api_name: str,
    application_number: str,
    force_refresh: bool = False,
) -> DocumentZip | dict:
    """書類Zipを取得する。取得できなかった場合は、そのまま返せるpayload（dict）を返す。"""
    normalized, resolve_warnings, resolve_error = await _resolve_application_number(
        client=client, quota=quota, raw_number=application_number, force_refresh=force_refresh
    )

    def failure(
        *,
        message: str,
        quota_block: dict | None,
        error: dict | None = None,
        ok: bool = False,
        source: str | None = None,
        warnings: list[str] | None = None,
    ) -> dict:
        payload = {
            "ok": ok,
            "found": False,
            "api": api_name,
            "input": _input_payload(normalized)
            if normalized
            else {"original": application_number, "normalized": None, "era_converted": False},
            "data": None,
            "quota": quota_block,
            "source": source,
            "fetched_at": now_iso(),
            "warnings": warnings or [],
            "message": message,
            "jplatpat_url": None,
        }
        if error is not None:
            payload["error"] = error
        return payload

    if normalized is None:
        assert resolve_error is not None
        return failure(
            message=resolve_error["message"],
            quota_block=resolve_error["quota"],
            error=resolve_error["error"],
            ok=resolve_error["ok"],
        )

    warnings = list(normalized.warnings) + resolve_warnings
    path = Path(files_dir) / api_name / f"{normalized.normalized}.zip"

    if not force_refresh:
        cached = await quota.get_cache(api_name, normalized.normalized)
        content = await asyncio.to_thread(_read_file, path) if cached else None
        if cached and content is not None:
            return DocumentZip(
                api_name=api_name,
                normalized=normalized,
                content=content,
                quota_block=await quota_block_from_status(quota, api_name, None),
                source="cache",
                fetched_at=cached[1],
                warnings=warnings,
            )

    try:
        await quota.ensure_available(api_name)
    except QuotaExceededError as exc:
        return failure(
            message=str(exc),
            quota_block={"remaining": 0, "daily_limit": exc.daily_limit, "warning": None},
            error={"http_status": None, "api_status_code": "203", "kind": "quota_exceeded"},
            warnings=warnings,
        )

    result = await client.get_zip(api_name, f"{api_name}/{normalized.normalized}")
    quota_block = await quota_block_from_status(quota, api_name, result.remain_access_count)

    if not result.ok:
        return failure(
            message=result.error.message if result.error else "不明なエラーです。",
            quota_block=quota_block,
            error=result.error.to_dict() if result.error else None,
            source="api",
            warnings=warnings + result.warnings,
        )
    if not result.found:
        return failure(
            message=api_status_info(result.status_code or "107").message,
            quota_block=quota_block,
            ok=True,
            source="api",
            warnings=warnings,
        )

    content = result.content or b""
    try:
        open_zip(content).close()
    except DocumentZipError as exc:
        return failure(
            message=str(exc),
            quota_block=quota_block,
            error={
                "http_status": 200,
                "api_status_code": None,
                "kind": ErrorKind.SERVER_ERROR.value,
            },
            source="api",
            warnings=warnings,
        )

    fetched_at = now_iso()
    try:
        await asyncio.to_thread(_write_file, path, content)
        fetched_at = await quota.set_cache(api_name, normalized.normalized, {"file": path.name})
    except OSError:
        logger.exception("Zipを保存できませんでした: %s", path)
        warnings.append(
            "取得した書類をサーバーに保存できませんでした。次回も特許庁APIのアクセス回数を消費します。"
        )
    return DocumentZip(
        api_name=api_name,
        normalized=normalized,
        content=content,
        quota_block=quota_block,
        source="api",
        fetched_at=fetched_at,
        warnings=warnings,
    )
