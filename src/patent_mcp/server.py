"""FastMCPエントリポイント・ツール定義（SPEC.md 7章, 9.3）。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier
from fastmcp.server.dependencies import get_access_token
from starlette.requests import Request
from starlette.responses import JSONResponse

from .apis import (
    applicant_attorney,
    applicant_attorney_cd,
    app_doc_cont_opinion_amendment,
    app_doc_cont_refusal_reason_decision,
    app_progress_simple,
    case_number_reference,
    cite_doc_info,
    divisional_app_info,
    jpp_fixed_address,
    patent_progress,
    pct_national_phase_application_number,
    priority_right_app_info,
    registration_info,
)
from .auth import TokenManager
from .client import JpoApiClient
from .config import Settings, get_settings
from .numbers import NumberValidationError, normalize_number
from .quota import QuotaManager

logger = logging.getLogger("patent_mcp")

_state: dict[str, Any] = {}


def _build_auth(settings: Settings) -> StaticTokenVerifier | None:
    """MCPサーバー入口でのBearer認証（SPEC.md 9.3）。

    `MCP_AUTH_TOKENS` の各トークンに、ログ用の匿名の利用者ID（user1, user2, ...）
    を割り当てる。実際のトークン文字列はログに出さない。
    """
    token_list = settings.mcp_auth_token_list
    if not token_list:
        logger.warning(
            "MCP_AUTH_TOKENS が設定されていません。認証なしでMCPサーバーに接続できます。"
        )
        return None
    tokens = {
        token: {"client_id": f"user{i + 1}", "scopes": []}
        for i, token in enumerate(token_list)
    }
    return StaticTokenVerifier(tokens=tokens)


def _caller_id() -> str:
    try:
        token = get_access_token()
    except Exception:  # noqa: BLE001 - 認証なし構成等では取得できない場合がある
        token = None
    return getattr(token, "client_id", None) or "unknown"


@asynccontextmanager
async def _lifespan(_server: FastMCP) -> AsyncIterator[None]:
    settings = get_settings()
    quota_manager = QuotaManager(settings)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http_client:
        token_manager = TokenManager(settings, http_client)
        jpo_client = JpoApiClient(settings, http_client, token_manager, quota_manager)
        _state["settings"] = settings
        _state["quota"] = quota_manager
        _state["client"] = jpo_client
        try:
            yield
        finally:
            _state.clear()


mcp = FastMCP(
    "patent_mcp",
    instructions=(
        "特許庁 特許情報取得API（特許経過情報）をMCPツールとして提供します。\n\n"
        "get_patent_progress／get_patent_progress_simple／get_divisional_app_info／"
        "get_priority_right_app_info／get_cite_doc_info／get_registration_info／get_case_number_reference／"
        "get_pct_national_phase_application_number など、特定の出願番号について情報を"
        "提示するツールは、出願番号からJ-PlatPatの固定URLをローカルで組み立てて"
        "返却値のトップレベルキー`jplatpat_url`（および`message`の末尾）に自動で"
        "含めます（追加の特許庁APIアクセスは発生しません）。そのため、J-PlatPatの"
        "URL案内のためだけに get_jpp_fixed_address を別途呼ぶ必要はありません。"
        "回答する際は、`message`の文言ではなく返却値の`jplatpat_url`キーの値を"
        "確認し、nullでなければその案件のURLとしてそのまま案内してください。\n\n"
        "出願人が提出した意見書・手続補正書の内容は get_application_documents、特許庁が"
        "発送した拒絶理由通知書・特許査定・拒絶査定・補正の却下の決定の内容は "
        "get_dispatched_documents で読めます。どちらも、まず出願番号だけで"
        "書類一覧を取得し、次に document_id を指定して本文を取得してください。\n\n"
        "登録後の権利者、年金の納付状況、存続期間満了日は get_registration_info で"
        "確認できます。\n\n"
        "申請人コードから氏名・名称は get_applicant_name、氏名・名称（完全一致）から"
        "申請人コードは get_applicant_code で調べられます。"
    ),
    auth=_build_auth(get_settings()),
    lifespan=_lifespan,
)


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> JSONResponse:
    """Docker healthcheck用（SPEC.md 9.2）。MCP認証を経由しない。"""
    return JSONResponse({"status": "ok"})


@mcp.tool
async def get_patent_progress(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許出願の経過情報を、特許庁の特許情報取得API（特許経過情報 app_progress）から取得する。

    出願番号に紐づく次の情報を返す：
    発明の名称、出願人・代理人（申請人コード付き）、出願日、公開番号・公開日、
    公表番号、登録番号・登録日、国際出願番号・国際公開番号、権利の抹消識別・
    存続期間満了日・権利消滅日、優先権基礎情報（パリ優先・国内優先）、原出願情報、
    分割出願群の情報（世代を含む）、および書類一覧（受付・発送・作成日、書類名、
    書類コード、書類実体の有無など）。審査の経過（拒絶理由通知、意見書、補正書、
    特許査定など）は書類一覧から時系列で読み取れる。また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。

    Args:
        application_number: 特許の出願番号。次のような表記を受け付け、自動で10桁
            （西暦4桁＋通番6桁）に変換する。
            「2020008423」「特願2020-008423」「特願平10-123456」「特願昭63-12345」
            出願番号として解釈できない場合は公開番号・公表番号（「JP2018045864A」
            「特開2018-045864」等）として解釈し、内部で出願番号に変換してから照会する
            （この場合のみ特許庁APIアクセスが1回増える。登録番号は未対応、変換したい
            場合は `get_case_number_reference` を使う）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：800回（事務所全体で共有）。
        - 平成・令和以外の番号は提供対象外（statusCode 111）。
    """
    caller = _caller_id()
    logger.info("[%s] get_patent_progress: %s (force_refresh=%s)", caller, application_number, force_refresh)
    return await patent_progress.fetch_patent_progress(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_patent_progress_simple(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許出願の経過情報を、特許庁の特許情報取得API（シンプル版特許経過情報
    app_progress_simple）から取得する。

    `get_patent_progress` との違いは、優先権基礎情報・原出願情報・分割出願群の情報を
    含まないことのみ。発明の名称、出願人・代理人、出願日、公開番号・公開日、公表番号、
    登録番号・登録日、国際出願番号・国際公開番号、権利の抹消識別・存続期間満了日・
    権利消滅日、書類一覧（受付・発送・作成日、書類名、書類コード、書類実体の有無など）
    は同じ内容を返す。優先権・原出願・分割出願の情報が不要な場合はこちらを使うと
    アクセス上限（800回/日、`get_patent_progress` とは別カウント）を節約できる。また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。


    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_patent_progress_simple: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await app_progress_simple.fetch_patent_progress_simple(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_divisional_app_info(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許分割出願情報を、特許庁の特許情報取得API（特許分割出願情報 divisional_app_info）
    から取得する。

    `get_patent_progress` とは異なり、発明の名称・出願人・書類一覧などは含まない。
    原出願情報（`parentApplicationNumber` 原出願番号、`filingDate` 出願日）と、
    分割出願群情報（各分割出願の出願番号、公開番号、登録番号、国際出願番号、
    権利の抹消識別・存続期間満了日・権利消滅日、分割出願の世代）のみを返す。

    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：60回（`get_patent_progress` とは別カウントで、事務所全体で共有）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_divisional_app_info: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await divisional_app_info.fetch_divisional_app_info(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_priority_right_app_info(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許優先基礎出願情報を、特許庁の特許情報取得API（特許優先基礎出願情報
    priority_right_app_info）から取得する。

    `get_patent_progress` とは異なり、発明の名称・出願人・書類一覧などは含まない。
    優先権基礎情報（パリ条約に基づく優先権の出願番号・主張日・国コード、国内優先権の
    四法コード・出願番号・国際出願番号・主張日）のみを返す。また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。


    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：60回（`get_patent_progress` とは別カウントで、事務所全体で共有）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_priority_right_app_info: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await priority_right_app_info.fetch_priority_right_app_info(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_case_number_reference(kind: str, case_number: str, force_refresh: bool = False) -> dict:
    """
    特許の出願番号・公開/公表番号・登録番号のいずれか1つを指定すると、同じ案件の
    他の番号種別（出願番号／公開番号／公表番号／登録番号／国際公開番号）を特許庁の
    特許情報取得API（特許番号参照 case_number_reference）から取得する。また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。


    Args:
        kind: 指定する番号の種別。"application"（出願番号）／"publication"
            （公開番号・公表番号）／"registration"（登録番号）のいずれか。
        case_number: `kind` に応じた番号。出願番号・公開/公表番号は
            `get_patent_progress` と同じ表記（和暦等）を受け付ける。登録番号は
            「特許第6036291号」「JP6036291B2」のような表記を受け付ける。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, input（kind・正規化前後の番号）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：100回（事務所全体で共有、他APIとは別カウント）。
        - 公開・公表番号が平成・令和以外の場合は提供対象外（statusCode 111）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_case_number_reference: %s/%s (force_refresh=%s)",
        caller,
        kind,
        case_number,
        force_refresh,
    )
    return await case_number_reference.fetch_case_number_reference(
        client=_state["client"],
        quota=_state["quota"],
        kind=kind,
        case_number=case_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_cite_doc_info(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許引用文献情報を、特許庁の特許情報取得API（特許引用文献情報 cite_doc_info）
    から取得する。

    `get_patent_progress` とは異なり、発明の名称・出願人・書類一覧などは含まない。
    審査で引用された特許文献情報（`patentDoc`：起案日、種別、引用順番、文献番号）と
    非特許文献情報（`nonPatentDoc`：起案日、種別、引用順番、文献分類、著者/翻訳者名、
    論文名/タイトル、刊行物名、発行国コード、発行所／発行者、発行／受入年月日、
    年月日フラグ、版数／巻／号数、引用頁）のみを返す。また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。


    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：100回（`get_patent_progress` とは別カウントで、事務所全体で共有）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_cite_doc_info: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await cite_doc_info.fetch_cite_doc_info(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_registration_info(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許の登録情報を、特許庁の特許情報取得API（特許登録情報 registration_info）から取得する。

    登録された特許について、登録番号・登録日、査定日・審決日、現在の権利者、発明の名称、
    請求項の数、存続期間満了日、次期年金納付期限、最終納付年分、抹消の理由と抹消日、
    更新日付を返す。権利が存続しているかは `data.summary.rightsStatus` に要約する。
    また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。

    登録されていない出願では `found` が false になる。審査の経過や書類一覧は
    `get_patent_progress` で確認する。年金の納付期限を判断するときは、`updateDate`
    （この情報の更新日付）以降の納付が反映されていない場合があることに注意し、
    特許庁の登録原簿等の公式情報でも確認するよう案内すること。

    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
            登録番号しか分からない場合は、先に `get_case_number_reference` で変換する。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, input（正規化前後の番号）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：400回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_registration_info: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await registration_info.fetch_registration_info(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_applicant_name(applicant_code: str, force_refresh: bool = False) -> dict:
    """
    申請人コードから、申請人（出願人・代理人）の氏名・名称を、特許庁の特許情報取得API
    （特許申請人氏名・名称 applicant_attorney_cd）で調べる。

    結果は `data.applicantAttorneyName` に入る。出願番号が分かっていて出願人・代理人を
    知りたいだけなら、氏名とコードの両方を返す `get_patent_progress` を使う。

    Args:
        applicant_code: 申請人コード（9桁の数字。例「718000266」）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, input（変換前後の値）, data, quota（残回数）,
        source（api/cache）, warnings, message を含む dict。
        特定の案件の情報ではないため、jplatpat_url は常に null。

    Notes:
        - 1日のアクセス上限：400回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_applicant_name: %s (force_refresh=%s)", caller, applicant_code, force_refresh
    )
    return await applicant_attorney_cd.fetch_applicant_name(
        client=_state["client"],
        quota=_state["quota"],
        applicant_code=applicant_code,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_applicant_code(applicant_name: str, force_refresh: bool = False) -> dict:
    """
    申請人（出願人・代理人）の氏名・名称から、申請人コードを、特許庁の特許情報取得API
    （特許申請人コード applicant_attorney）で調べる。

    結果は `data.applicantAttorney`（`applicantAttorneyCd` 申請人コードと `name` 氏名・名称の
    配列）に入る。同じ氏名・名称の申請人が複数いると、複数件返ることがある。その場合は
    どれが目的の申請人かを決めつけず、候補として示すこと。

    検索は完全一致のみで、部分一致やあいまい検索はできない。「株式会社」等も含めた正式な
    名称を指定する。半角文字は自動で全角に変換する。この申請人の出願の一覧を取得する
    機能はない。

    Args:
        applicant_name: 申請人の氏名・名称（例「特許庁長官」）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, input（変換前後の値）, data, quota（残回数）,
        source（api/cache）, warnings, message を含む dict。
        特定の案件の情報ではないため、jplatpat_url は常に null。

    Notes:
        - 1日のアクセス上限：400回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_applicant_code: %s (force_refresh=%s)", caller, applicant_name, force_refresh
    )
    return await applicant_attorney.fetch_applicant_code(
        client=_state["client"],
        quota=_state["quota"],
        applicant_name=applicant_name,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_jpp_fixed_address(application_number: str, force_refresh: bool = False) -> dict:
    """
    特許出願のJ-PlatPat（特許情報プラットフォーム）固定アドレスを、特許庁の
    特許情報取得API（特許J-PlatPat固定アドレス取得 jpp_fixed_address）から取得する。

    出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。

    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data（`URL`キーにJ-PlatPatのURL）,
        quota（残回数）, source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：400回（`get_patent_progress` とは別カウントで、事務所全体で共有）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_jpp_fixed_address: %s (force_refresh=%s)",
        caller,
        application_number,
        force_refresh,
    )
    return await jpp_fixed_address.fetch_jpp_fixed_address(
        client=_state["client"],
        quota=_state["quota"],
        application_number=application_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_pct_national_phase_application_number(
    kind: str, case_number: str, force_refresh: bool = False
) -> dict:
    """
    PCT出願（国際出願）の国際出願番号または国際公開番号を指定すると、そのPCT出願が
    日本国内移行した後の（国内の）出願番号を、特許庁の特許情報取得API（特許PCT出願の
    日本国内移行後の出願番号取得 pct_national_phase_application_number）から取得する。
    また、出願番号に対応するJ-PlatPat上の案件ページのURLを1つ返す。


    Args:
        kind: 指定する番号の種別。"international_application"（国際出願番号）／
            "international_publication"（国際公開番号）のいずれか。
        case_number: `kind` に応じた番号。国際出願番号は「PCT/JP2020/012345」のような
            表記、国際公開番号は「WO2020/123456」のような表記を受け付ける
            （`normalize_patent_number` と同じ変換）。
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, input（kind・正規化前後の番号）, data（`applicationNumber`キーに
        日本国内移行後の出願番号）, quota（残回数）, source（api/cache）, warnings,
        message, jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：400回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_pct_national_phase_application_number: %s/%s (force_refresh=%s)",
        caller,
        kind,
        case_number,
        force_refresh,
    )
    return await pct_national_phase_application_number.fetch_pct_national_phase_application_number(
        client=_state["client"],
        quota=_state["quota"],
        kind=kind,
        case_number=case_number,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_application_documents(
    application_number: str,
    document_id: str | None = None,
    offset: int = 0,
    force_refresh: bool = False,
) -> dict:
    """
    特許出願で出願人が提出した意見書・手続補正書の中身を、特許庁の特許情報取得API
    （特許申請書類 app_doc_cont_opinion_amendment）から取得する。

    2段階で使う：
    1. `document_id` を省略すると書類一覧（`data.documents`）を返す。各書類の種別、提出日、
       対応する発送番号、出願人・代理人名、本文の文字数、画像ファイル名、手続補正書では
       補正対象の書類名・項目・補正方法・請求項の増減数が分かる。
    2. 一覧の `document_id` を指定すると、その書類の本文（`data.text`）を返す。
    2回目以降は保存済みの書類を使うため、キャッシュ期間内はAPIのアクセス回数を消費しない。

    本文中の `<u>` は下線で、手続補正書では補正箇所を示す。画像（図面・数式等）は
    「［画像: ファイル名］」として位置だけを示し、画像自体は返さない。住所・電話番号・
    納付番号は返さない。拒絶理由通知書や査定など、特許庁が発送した書類は
    `get_dispatched_documents` で取得する。

    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        document_id: 一覧で得た書類ID（例「A53_50800695453」）。省略すると一覧を返す。
        offset: 本文の読み出し開始位置（文字数）。本文は1回に最大3万文字で、続きが
            あれば `data.next_offset` に次の値が入る。
        force_refresh: True のとき、保存済みの書類を使わず API を呼び出す。

    Returns:
        ok, found, input（正規化前後の番号）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：200回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_application_documents: %s document_id=%s (force_refresh=%s)",
        caller,
        application_number,
        document_id,
        force_refresh,
    )
    return await app_doc_cont_opinion_amendment.fetch_application_documents(
        client=_state["client"],
        quota=_state["quota"],
        files_dir=_state["settings"].files_dir,
        application_number=application_number,
        document_id=document_id,
        offset=offset,
        force_refresh=force_refresh,
    )


@mcp.tool
async def get_dispatched_documents(
    application_number: str,
    document_id: str | None = None,
    offset: int = 0,
    force_refresh: bool = False,
) -> dict:
    """
    特許庁が発送した審査書類（拒絶理由通知書・特許査定・拒絶査定・補正の却下の決定）の
    中身を、特許庁の特許情報取得API（特許発送書類 app_doc_cont_refusal_reason_decision）
    から取得する。拒絶の理由、引用文献の指摘、査定の内容などを確認できる。

    2段階で使う：
    1. `document_id` を省略すると書類一覧（`data.documents`）を返す。各書類の種別、起案日、
       審査官名、宛先、適用条文、前置審査かどうか、本文の文字数、画像ファイル名、特許査定
       では発明の名称と請求項の数が分かる。
    2. 一覧の `document_id` を指定すると、その書類の本文（`data.text`）を返す。
    2回目以降は保存済みの書類を使うため、キャッシュ期間内はAPIのアクセス回数を消費しない。

    `draftingDate` は起案日で、発送日ではない。応答期限の計算に使う発送日は、
    `get_patent_progress` の書類一覧（`legalDate`）で確認する。画像は「［画像: ファイル名］」
    として位置だけを示し、画像自体は返さない。出願人が提出した意見書・手続補正書は
    `get_application_documents` で取得する。

    Args:
        application_number: 特許の出願番号（`get_patent_progress` と同じ表記を受け付ける。
            公開番号・公表番号を渡した場合の自動変換も`get_patent_progress`と同様）。
        document_id: 一覧で得た書類ID（例「06108061091」）。省略すると一覧を返す。
        offset: 本文の読み出し開始位置（文字数）。本文は1回に最大3万文字で、続きが
            あれば `data.next_offset` に次の値が入る。
        force_refresh: True のとき、保存済みの書類を使わず API を呼び出す。

    Returns:
        ok, found, input（正規化前後の番号）, data, quota（残回数）,
        source（api/cache）, warnings, message,
        jplatpat_url（J-PlatPat固定URL。組み立てられない場合はnull）を含む dict。

    Notes:
        - 1日のアクセス上限：200回（事務所全体で共有、他APIとは別カウント）。
    """
    caller = _caller_id()
    logger.info(
        "[%s] get_dispatched_documents: %s document_id=%s (force_refresh=%s)",
        caller,
        application_number,
        document_id,
        force_refresh,
    )
    return await app_doc_cont_refusal_reason_decision.fetch_dispatched_documents(
        client=_state["client"],
        quota=_state["quota"],
        files_dir=_state["settings"].files_dir,
        application_number=application_number,
        document_id=document_id,
        offset=offset,
        force_refresh=force_refresh,
    )


@mcp.tool
def normalize_patent_number(number: str, kind: str = "auto") -> dict:
    """
    特許の出願番号・公開番号などを、特許庁API用の形式に変換する（API回数は消費しない）。
    和暦（昭和・平成・令和）は西暦に変換する。
    kind: "application" | "publication" | "international_application" |
          "international_publication" | "registration" | "auto"
    """
    try:
        result = normalize_number(number, kind=kind)
    except NumberValidationError as exc:
        return {
            "ok": False,
            "api": "normalize_patent_number",
            "input": {"original": number, "normalized": None, "era_converted": False},
            "data": None,
            "warnings": [],
            "message": exc.message,
            "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
        }
    return {
        "ok": True,
        "api": "normalize_patent_number",
        "input": {
            "original": result.original,
            "normalized": result.normalized,
            "number_type": result.number_type,
            "era_converted": result.era_converted,
        },
        "data": {"normalized": result.normalized, "number_type": result.number_type},
        "warnings": result.warnings,
        "message": "変換しました。",
    }


@mcp.tool
async def get_api_quota_status() -> dict:
    """
    特許庁APIの、API毎の1日あたりアクセス上限・本日の使用数（自前カウント）・
    APIが最後に返した残回数とその取得時刻を返す（API回数は消費しない）。
    """
    quota = _state["quota"]
    api_names = [
        patent_progress.API_NAME,
        app_progress_simple.API_NAME,
        divisional_app_info.API_NAME,
        priority_right_app_info.API_NAME,
        case_number_reference.API_NAME,
        cite_doc_info.API_NAME,
        jpp_fixed_address.API_NAME,
        pct_national_phase_application_number.API_NAME,
        app_doc_cont_opinion_amendment.API_NAME,
        app_doc_cont_refusal_reason_decision.API_NAME,
        registration_info.API_NAME,
        applicant_attorney_cd.API_NAME,
        applicant_attorney.API_NAME,
    ]
    apis = {}
    for api_name in api_names:
        status = await quota.get_status(api_name)
        apis[status.api_name] = {
            "daily_limit": status.daily_limit,
            "used_today": status.used_today,
            "remote_remaining": status.remote_remaining,
            "remote_fetched_at": status.remote_fetched_at,
            "warning": status.warning,
        }
    return {"ok": True, "apis": apis}


def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    mcp.run(transport="http", host=settings.mcp_host, port=settings.mcp_port)


if __name__ == "__main__":
    main()
