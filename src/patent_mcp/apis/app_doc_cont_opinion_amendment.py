"""特許申請書類取得API（app_doc_cont_opinion_amendment）。SPEC.md 3.15。

出願人が提出した意見書・手続補正書を、一覧または本文で返す。
"""

from __future__ import annotations

from ..client import JpoApiClient
from ..quota import QuotaManager
from ._document_files import fetch_documents

API_NAME = "app_doc_cont_opinion_amendment"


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
    return await fetch_documents(
        client=client,
        quota=quota,
        files_dir=files_dir,
        api_name=API_NAME,
        label="申請書類",
        application_number=application_number,
        document_id=document_id,
        offset=offset,
        force_refresh=force_refresh,
    )
