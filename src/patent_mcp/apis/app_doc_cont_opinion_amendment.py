"""特許申請書類取得API（app_doc_cont_opinion_amendment）。SPEC.md 3.15。

意見書・手続補正書の実体をZip（XML）で取得し、`document_id` の指定が無ければ書類一覧を、
あればその書類の本文を返す。
"""

from __future__ import annotations

import asyncio

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._common import add_date_iso, jplatpat_hint
from ._document_files import fetch_document_zip
from ._document_xml import parse_document_zip

API_NAME = "app_doc_cont_opinion_amendment"

#: 1回の呼び出しで返す本文の最大文字数
TEXT_PAGE_CHARS = 30_000


def _message(base: str, quota_block: dict, application_number: str) -> str:
    remaining = quota_block.get("remaining")
    if remaining is not None:
        base = f"{base}本日の残りアクセス回数：{remaining}回"
    return f"{base}\n{jplatpat_hint(application_number)}"


async def fetch_application_documents(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    files_dir: str,
    application_number: str,
    document_id: str | None = None,
    offset: int = 0,
    force_refresh: bool = False,
) -> dict:
    """`get_application_documents` MCPツールの実体。"""
    fetched = await fetch_document_zip(
        client=client,
        quota=quota,
        files_dir=files_dir,
        api_name=API_NAME,
        application_number=application_number,
        force_refresh=force_refresh,
    )
    if isinstance(fetched, dict):
        return fetched

    documents, warnings = await asyncio.to_thread(parse_document_zip, fetched.content)
    number = fetched.normalized.normalized
    for document in documents:
        add_date_iso(document.info, "submissionDate")

    if not document_id:
        return fetched.payload(
            data={"applicationNumber": number, "documents": [d.info for d in documents]},
            warnings=warnings,
            message=_message(
                f"申請書類が{len(documents)}件あります。本文は document_id を指定して取得してください。",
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
