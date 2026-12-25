"""書類Zipを返すAPI（1-8〜1-10）で共有する取得・保存処理（SPEC.md 3.15, 3.16, 6章）。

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
    add_date_iso,
    build_jplatpat_url,
    jplatpat_hint,
    now_iso,
    quota_block_from_status,
)
from ._document_xml import DocumentZipError, open_zip, parse_document_zip

logger = logging.getLogger(__name__)

#: 1回の呼び出しで返す本文の最大文字数
TEXT_PAGE_CHARS = 30_000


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


def _message(base: str, quota_block: dict, application_number: str) -> str:
    remaining = quota_block.get("remaining")
    if remaining is not None:
        base = f"{base}本日の残りアクセス回数：{remaining}回"
    return f"{base}\n{jplatpat_hint(application_number)}"


async def fetch_documents(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    files_dir: str,
    api_name: str,
    label: str,
    application_number: str,
    document_id: str | None = None,
    offset: int = 0,
    force_refresh: bool = False,
) -> dict:
    """書類一覧（`document_id` なし）または1書類の本文（あり）を返す共通フロー。

    `label` は利用者向けメッセージに使う書類の呼び名（「申請書類」等）。
    """
    fetched = await fetch_document_zip(
        client=client,
        quota=quota,
        files_dir=files_dir,
        api_name=api_name,
        application_number=application_number,
        force_refresh=force_refresh,
    )
    if isinstance(fetched, dict):
        return fetched

    documents, warnings = await asyncio.to_thread(parse_document_zip, fetched.content)
    number = fetched.normalized.normalized
    for document in documents:
        add_date_iso(document.info, "submissionDate")
        add_date_iso(document.info, "draftingDate")

    if not document_id:
        return fetched.payload(
            data={"applicationNumber": number, "documents": [d.info for d in documents]},
            warnings=warnings,
            message=_message(
                f"{label}が{len(documents)}件あります。本文は document_id を指定して取得してください。",
                fetched.quota_block,
                number,
            ),
        )

    document = next((d for d in documents if d.document_id == document_id), None)
    validation_error = {"http_status": None, "api_status_code": None, "kind": "validation"}
    if document is None:
        return fetched.payload(
            data={"applicationNumber": number, "document_ids": [d.document_id for d in documents]},
            warnings=warnings,
            message=f"document_id「{document_id}」の書類はありません。"
            "data.document_ids のいずれかを指定してください。",
            error=validation_error,
        )
    total = len(document.text)
    if offset < 0 or (offset and offset >= total):
        return fetched.payload(
            data=None,
            warnings=warnings,
            message=f"offset は0以上{total}未満で指定してください。",
            error=validation_error,
        )

    end = min(offset + TEXT_PAGE_CHARS, total)
    next_offset = end if end < total else None
    note = "取得しました。"
    if next_offset is not None:
        note = (
            f"全{total}文字のうち{offset + 1}〜{end}文字目です。"
            f"続きは offset={next_offset} を指定してください。"
        )
    return fetched.payload(
        data={
            "applicationNumber": number,
            "document": document.info,
            "text": document.text[offset:end],
            "offset": offset,
            "next_offset": next_offset,
        },
        warnings=warnings,
        message=_message(note, fetched.quota_block, number),
    )
