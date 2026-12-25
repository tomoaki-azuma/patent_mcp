"""特許発送書類取得API（app_doc_cont_refusal_reason_decision）。SPEC.md 3.16。

特許庁が発送した拒絶理由通知書・特許査定・拒絶査定・補正の却下の決定を、一覧または
本文で返す。
"""

from __future__ import annotations

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._document_files import fetch_documents

API_NAME = "app_doc_cont_refusal_reason_decision"


async def fetch_dispatched_documents(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    files_dir: str,
    application_number: str,
    document_id: str | None = None,
    offset: int = 0,
    force_refresh: bool = False,
) -> dict:
    """`get_dispatched_documents` MCPツールの実体。"""
    return await fetch_documents(
        client=client,
        quota=quota,
        files_dir=files_dir,
        api_name=API_NAME,
        label="発送書類",
        application_number=application_number,
        document_id=document_id,
        offset=offset,
        force_refresh=force_refresh,
    )
