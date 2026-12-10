"""app_progress / app_progress_simple 系APIで共有するモデル・加工・取得処理。

SPEC.md 3.7, 3.8 の「MCPツールの返却で行う加工」はこれらのAPI間で共通のため、
ここに1箇所にまとめる。各APIファイル（patent_progress.py, app_progress_simple.py）は、
固有のレスポンスモデルの定義と、`fetch_progress` を呼ぶ薄いラッパーだけを持つ。
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from .. import codes, document_codes
from ..client import JpoApiClient
from ..errors import api_status_info
from ..numbers import (
    NormalizedNumber,
    NumberValidationError,
    normalize_application_number,
    normalize_publication_number,
)
from ..quota import QuotaExceededError, QuotaManager

JST = ZoneInfo("Asia/Tokyo")

# 応答データがこのサイズ（バイト）を超えたら警告を付ける（SPEC.md 7.4）
LARGE_RESPONSE_WARN_BYTES = 200_000

_TOP_LEVEL_DATE_FIELDS = (
    "filingDate",
    "publicationDate",
    "registrationDate",
    "internationalPublicationDate",
    "expireDate",
    "disappearanceDate",
)


# --- app_progress / app_progress_simple で共通のレスポンスモデル ---


class AllowExtra(BaseModel):
    model_config = ConfigDict(extra="allow")


class ApplicantAttorney(AllowExtra):
    applicantAttorneyCd: str = ""
    repeatNumber: str = ""
    name: str = ""
    applicantAttorneyClass: str = ""


class DocumentListItem(AllowExtra):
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


class BibliographyInformation(AllowExtra):
    numberType: str = ""
    number: str = ""
    documentList: list[DocumentListItem] = Field(default_factory=list)


class PriorityRightInformation(AllowExtra):
    parisPriorityApplicationNumber: str = ""
    parisPriorityDate: str = ""
    parisPriorityCountryCd: str = ""
    nationalPriorityLawCd: str = ""
    nationalPriorityApplicationNumber: str = ""
    nationalPriorityInternationalApplicationNumber: str = ""
    nationalPriorityDate: str = ""


class ParentApplicationInformation(AllowExtra):
    parentApplicationNumber: str = ""
    filingDate: str = ""


class DivisionalApplicationInformation(AllowExtra):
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


# --- 加工処理で使う共通ヘルパー（各APIのenrich関数から利用する） ---


def _iso_date(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{8}", value):
        return f"{value[0:4]}-{value[4:6]}-{value[6:8]}"
    return None


def add_date_iso(d: dict, field: str) -> None:
    iso = _iso_date(d.get(field))
    if iso:
        d[f"{field}_iso"] = iso


def add_code_name(d: dict, field: str, table: dict[str, str]) -> None:
    value = d.get(field)
    if isinstance(value, str):
        name = codes.code_name(table, value)
        if name:
            d[f"{field}_name"] = name


def add_document_code_name(d: dict, field: str) -> None:
    """documentCode（中間書類コード）に`*_name`を併記する。件数が多い（約1,357件）
    ため`document_codes`モジュール（SQLite参照）を使う（docs/DECISIONS.md参照）。"""
    value = d.get(field)
    if isinstance(value, str):
        name = document_codes.get_document_code_name(value)
        if name:
            d[f"{field}_name"] = name


# --- app_progress / app_progress_simple 専用の加工（SPEC.md 3.7, 3.8） ---


#: erasureIdentifierのうち「抹消なし」を意味する値。コード表05310（登録マスタ）で
#: "00"＝「抹消されていない」と確定済み（docs/DECISIONS.md参照。codes.ERASURE_IDENTIFIER）。
_ERASURE_IDENTIFIER_NONE_VALUES = {"", "00"}


def _build_rights_status(data: dict) -> str:
    # erasureIdentifier（コード表05310）に「抹消なし」以外の値があれば、
    # その具体的な抹消理由（年金不納／存続期間満了／放棄 等）で確定的に言い切る。
    # disappearanceDate（本権利消滅日）があれば日付も併記する。コード表に無い
    # 未知の値が返ってきた場合のみ、理由不明のまま曖昧な表現に留める
    # （docs/DECISIONS.md参照）。
    erasure_identifier = data.get("erasureIdentifier") or ""
    disappearance_date = data.get("disappearanceDate")
    display_date = data.get("disappearanceDate_iso") or disappearance_date

    if erasure_identifier and erasure_identifier not in _ERASURE_IDENTIFIER_NONE_VALUES:
        reason = codes.code_name(codes.ERASURE_IDENTIFIER, erasure_identifier)
        if reason is None:
            return (
                "権利が抹消されている可能性があります"
                f"（erasureIdentifier={erasure_identifier!r}は未知の値です。"
                "詳細は書類一覧を確認してください）。"
            )
        if display_date:
            return f"権利消滅（{reason}、{display_date}）"
        return f"権利消滅（{reason}）"

    if disappearance_date:
        # erasureIdentifierが「抹消なし」または空だがdisappearanceDateがある
        # イレギュラーなケース（通常は両方そろって入る想定）。
        return f"権利消滅（{display_date}）"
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


def enrich_progress_data(data: dict) -> dict:
    """app_progress系APIの加工（*_iso／*_name併記、書類一覧の並べ替え、summary付与）。

    `priorityRightInformation`／`parentApplicationInformation`／
    `divisionalApplicationInformation` は app_progress_simple には存在しないため、
    キーが無ければ何もしない。app_progress と app_progress_simple の両方で共有する。

    `erasureIdentifier`（コード表05310）・`nationalPriorityLawCd`（コード表01290）・
    `documentList.documentCode`（コード表C0840／C0860）は、いずれもユーザー提供の
    マスタコード表PDFで入手済み（2026-12-09、docs/DECISIONS.md参照）。
    """
    add_code_name(data, "erasureIdentifier", codes.ERASURE_IDENTIFIER)

    for field in _TOP_LEVEL_DATE_FIELDS:
        add_date_iso(data, field)

    for attorney in data.get("applicantAttorney", []):
        add_code_name(attorney, "applicantAttorneyClass", codes.APPLICANT_ATTORNEY_CLASS)

    for priority in data.get("priorityRightInformation", []):
        add_date_iso(priority, "parisPriorityDate")
        add_date_iso(priority, "nationalPriorityDate")
        add_code_name(priority, "nationalPriorityLawCd", codes.NATIONAL_PRIORITY_LAW_CD)

    parent = data.get("parentApplicationInformation")
    if parent:
        add_date_iso(parent, "filingDate")

    for divisional in data.get("divisionalApplicationInformation", []):
        add_date_iso(divisional, "expireDate")
        add_date_iso(divisional, "disappearanceDate")
        add_code_name(divisional, "erasureIdentifier", codes.ERASURE_IDENTIFIER)

    for bibliography in data.get("bibliographyInformation", []):
        add_code_name(bibliography, "numberType", codes.NUMBER_TYPE)
        documents = bibliography.get("documentList", [])
        for document in documents:
            add_date_iso(document, "legalDate")
            add_code_name(document, "irirFlg", codes.IB_DOCUMENT_FLAG)
            add_code_name(document, "availabilityFlag", codes.DOCUMENT_EXISTENCE)
            add_code_name(document, "documentSeparator", codes.DOCUMENT_SEPARATOR)
            add_document_code_name(document, "documentCode")
        documents.sort(key=lambda doc: doc.get("legalDate") or "")
        bibliography["documentList"] = documents

    data["summary"] = _build_summary(data)
    return data


# --- 取得処理（正規化・キャッシュ・上限チェック・API呼び出しを束ねる） ---


def now_iso() -> str:
    return datetime.now(JST).isoformat()


def _input_payload(normalized: NormalizedNumber) -> dict:
    return {
        "original": normalized.original,
        "normalized": normalized.normalized,
        "era_converted": normalized.era_converted,
    }


async def quota_block_from_status(quota: QuotaManager, api_name: str, remain_from_response: int | None) -> dict:
    status = await quota.get_status(api_name)
    remaining = remain_from_response if remain_from_response is not None else status.remaining
    return {
        "remaining": remaining,
        "daily_limit": status.daily_limit,
        "warning": status.warning,
    }


#: J-PlatPatの固定URLの形。出願番号（西暦4桁＋通番6桁の10桁）から機械的に組み立てられる
#: ことをブラウザで実際に確認済み（docs/DECISIONS.md参照）。法域コードは「10」固定で、
#: 本リポジトリが扱う出願番号はすべて特許（`normalize_application_number`が実用新案等を
#: 拒否するため）なので、実用新案用の別コードを考慮する必要はない。
_JPLATPAT_FIXED_ADDRESS_TEMPLATE = "https://www.j-platpat.inpit.go.jp/c1801/PU/JP-{year}-{seq}/10/ja"


def build_jplatpat_url(application_number_10digit: str | None) -> str | None:
    """正規化済み出願番号（10桁）からJ-PlatPat固定URLを組み立てる。

    形式に合わない場合はNoneを返す（API呼び出しなしのローカル変換）。
    """
    if not application_number_10digit or not re.fullmatch(
        r"[0-9]{10}", application_number_10digit
    ):
        return None
    year, seq = application_number_10digit[:4], application_number_10digit[4:]
    return _JPLATPAT_FIXED_ADDRESS_TEMPLATE.format(year=year, seq=seq)


#: 出願番号からURLを組み立てられなかった場合のフォールバック文言。
JPP_FIXED_ADDRESS_HINT = (
    "🔗 詳細はJ-PlatPatで確認できます（「jplatpatを確認して」とお尋ねください）。"
)


def jplatpat_hint(application_number_10digit: str | None) -> str:
    """出願番号からJ-PlatPat固定URLを案内する一文を組み立てる。URLが組み立てられなければ
    フォールバック文言を返す。"""
    url = build_jplatpat_url(application_number_10digit)
    if url:
        return f"🔗 詳細はJ-PlatPatで確認できます：{url}"
    return JPP_FIXED_ADDRESS_HINT


def build_reference_success_payload(
    *,
    api_name: str,
    input_payload: dict,
    data: dict,
    quota_block: dict,
    source: str,
    fetched_at: str,
    warnings: list[str],
) -> dict:
    """`case_number_reference`／`pct_national_phase_application_number`用の成功payload。

    `fetch_progress`とはURL形状が異なり専用の取得フローを使うが、J-PlatPat URLの
    組み立てとmessage生成は共通化する。`data`は`applicationNumber`キーを持つ
    レスポンスデータ（生データ。enrich等の加工はしない）。
    """
    remaining = quota_block.get("remaining")
    base = (
        "取得しました。"
        if remaining is None
        else f"取得しました。本日の残りアクセス回数：{remaining}回"
    )
    application_number = data.get("applicationNumber")
    return {
        "ok": True,
        "found": True,
        "api": api_name,
        "input": input_payload,
        "data": data,
        "quota": quota_block,
        "source": source,
        "fetched_at": fetched_at,
        "warnings": warnings,
        "message": f"{base}\n{jplatpat_hint(application_number)}",
        "jplatpat_url": build_jplatpat_url(application_number),
    }


def _success_message(
    quota_block: dict,
    *,
    application_number: str | None = None,
    suggest_jpp_fixed_address: bool = True,
) -> str:
    remaining = quota_block.get("remaining")
    base = (
        "取得しました。"
        if remaining is None
        else f"取得しました。本日の残りアクセス回数：{remaining}回"
    )
    if suggest_jpp_fixed_address:
        return f"{base}\n{jplatpat_hint(application_number)}"
    return base


def _build_success_payload(
    *,
    api_name: str,
    normalized: NormalizedNumber,
    raw_data: dict,
    enrich: Callable[[dict], dict],
    quota_block: dict,
    source: str,
    fetched_at: str,
    warnings: list[str],
    suggest_jpp_fixed_address: bool,
) -> dict:
    """生データ（`raw_data`）から`enrich`・`message`を組み立てる。

    api経由・cache経由のどちらでも同じ関数を通すことで、enrichやmessage生成の
    ロジックを変更した際に、キャッシュから返るデータにも常に最新ロジックが
    適用されるようにする（docs/DECISIONS.md参照）。
    """
    enriched = enrich(copy.deepcopy(raw_data))

    all_warnings = list(warnings)
    size_bytes = len(json.dumps(enriched, ensure_ascii=False).encode("utf-8"))
    if size_bytes > LARGE_RESPONSE_WARN_BYTES:
        all_warnings.append(
            "レスポンスのデータサイズが大きいため、必要な項目に絞って確認することを推奨します。"
        )

    return {
        "ok": True,
        "found": True,
        "api": api_name,
        "input": _input_payload(normalized),
        "data": enriched,
        "quota": quota_block,
        "source": source,
        "fetched_at": fetched_at,
        "warnings": all_warnings,
        "message": _success_message(
            quota_block,
            application_number=normalized.normalized,
            suggest_jpp_fixed_address=suggest_jpp_fixed_address,
        ),
        # message文中の自然文だけに頼らず、呼び出し側が確実に拾えるよう
        # トップレベルのキーとしても常にURLを持たせる（docs/DECISIONS.md参照）。
        "jplatpat_url": build_jplatpat_url(normalized.normalized),
    }


async def _resolve_application_number(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    raw_number: str,
    force_refresh: bool,
) -> tuple[NormalizedNumber | None, list[str], dict | None]:
    """出願番号として正規化できなければ、公開番号として解釈し
    `case_number_reference`経由で出願番号に変換する（docs/DECISIONS.md参照）。

    戻り値：
    - 成功時： (出願番号のNormalizedNumber, 追加warnings, None)
    - 失敗時： (None, [], {"ok", "found", "message", "error", "quota"}）
      呼び出し元がこのdictを使ってペイロードを組み立てる
    """
    try:
        return normalize_application_number(raw_number), [], None
    except NumberValidationError as app_exc:
        app_error_message = app_exc.message

    try:
        normalize_publication_number(raw_number)
    except NumberValidationError:
        # 出願番号としても公開番号としても解釈できない → 元の出願番号エラーを返す
        return (
            None,
            [],
            {
                "ok": False,
                "found": False,
                "message": app_error_message,
                "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
                "quota": None,
            },
        )

    # 循環import回避のため関数内で遅延import（case_number_reference.pyは本モジュールに依存する）
    from .case_number_reference import fetch_case_number_reference

    cnr_result = await fetch_case_number_reference(
        client=client,
        quota=quota,
        kind="publication",
        case_number=raw_number,
        force_refresh=force_refresh,
    )
    if not cnr_result.get("ok"):
        return (
            None,
            [],
            {
                "ok": False,
                "found": False,
                "message": (
                    "公開番号として解釈しましたが、出願番号への変換に失敗しました："
                    f"{cnr_result.get('message', '')}"
                ),
                "error": cnr_result.get("error")
                or {"http_status": None, "api_status_code": None, "kind": "unknown"},
                "quota": cnr_result.get("quota"),
            },
        )
    if not cnr_result.get("found"):
        return (
            None,
            [],
            {
                "ok": True,
                "found": False,
                "message": "公開番号として解釈しましたが、対応する出願番号が見つかりませんでした。",
                "error": None,
                "quota": cnr_result.get("quota"),
            },
        )

    resolved = (cnr_result.get("data") or {}).get("applicationNumber") or ""
    try:
        normalized = normalize_application_number(resolved)
    except NumberValidationError:
        return (
            None,
            [],
            {
                "ok": False,
                "found": False,
                "message": "公開番号から変換された出願番号の形式が不正でした。",
                "error": {"http_status": None, "api_status_code": None, "kind": "validation"},
                "quota": cnr_result.get("quota"),
            },
        )
    # inputに表示する「original」はユーザーが実際に入力した公開番号のままにする
    normalized.original = raw_number
    warning = f"公開番号として解釈し、出願番号 {normalized.normalized} に変換して照会しました。"
    return normalized, [warning], None


async def fetch_progress(
    *,
    client: JpoApiClient,
    quota: QuotaManager,
    api_name: str,
    path_prefix: str,
    data_model: type[BaseModel],
    enrich: Callable[[dict], dict],
    application_number: str,
    force_refresh: bool = False,
    suggest_jpp_fixed_address: bool = True,
) -> dict:
    """出願番号1件を引数に取るJSON系APIの共通フロー（SPEC.md 6, 7.4）。

    正規化 → キャッシュ確認 → 上限チェック → API呼び出し → `data_model` でパース
    → 加工（`enrich`）→ キャッシュ保存、の順で行う。
    app_progress・app_progress_simple・divisional_app_info など、出願番号のみを
    引数に取るAPIで共有する。`enrich` はAPIごとに異なる加工処理を渡す。

    `application_number`が出願番号として解釈できない場合は、公開番号として解釈できないか
    試し、できれば`case_number_reference`で出願番号に変換してから続行する
    （docs/DECISIONS.md参照。公開番号指定時のみ追加で1回APIアクセスを消費する）。
    """
    normalized, resolve_warnings, resolve_error = await _resolve_application_number(
        client=client,
        quota=quota,
        raw_number=application_number,
        force_refresh=force_refresh,
    )
    if normalized is None:
        assert resolve_error is not None
        return {
            "ok": resolve_error["ok"],
            "found": resolve_error["found"],
            "api": api_name,
            "input": {"original": application_number, "normalized": None, "era_converted": False},
            "data": None,
            "quota": resolve_error["quota"],
            "source": None,
            "fetched_at": now_iso(),
            "warnings": [],
            "message": resolve_error["message"],
            "error": resolve_error["error"],
            "jplatpat_url": None,
        }

    warnings = list(normalized.warnings) + resolve_warnings

    if not force_refresh:
        cached = await quota.get_cache(api_name, normalized.normalized)
        if cached is not None:
            cached_payload, fetched_at = cached
            raw_data = cached_payload.get("raw_data")
            if raw_data is not None:
                # 生データのみキャッシュから復元し、enrich／messageは常に現在のロジックで
                # 作り直す（docs/DECISIONS.md参照：ロジック変更後も古いキャッシュが
                # 加工済みのmessage・summaryを返し続けないようにするため）。
                quota_block = cached_payload.get("quota") or await quota_block_from_status(
                    quota, api_name, None
                )
                return _build_success_payload(
                    api_name=api_name,
                    normalized=normalized,
                    raw_data=raw_data,
                    enrich=enrich,
                    quota_block=quota_block,
                    source="cache",
                    fetched_at=fetched_at,
                    warnings=warnings,
                    suggest_jpp_fixed_address=suggest_jpp_fixed_address,
                )
            # raw_dataを持たない旧形式のキャッシュ（移行前に保存されたもの）は無視し、
            # APIを呼び直して新形式で保存し直す。

    try:
        await quota.ensure_available(api_name)
    except QuotaExceededError as exc:
        return {
            "ok": False,
            "found": False,
            "api": api_name,
            "input": _input_payload(normalized),
            "data": None,
            "quota": {"remaining": 0, "daily_limit": exc.daily_limit, "warning": None},
            "source": None,
            "fetched_at": now_iso(),
            "warnings": warnings,
            "message": str(exc),
            "error": {"http_status": None, "api_status_code": "203", "kind": "quota_exceeded"},
            "jplatpat_url": None,
        }

    result = await client.get_json(api_name, f"{path_prefix}/{normalized.normalized}")
    quota_block = await quota_block_from_status(quota, api_name, result.remain_access_count)

    if not result.ok:
        return {
            "ok": False,
            "found": False,
            "api": api_name,
            "input": _input_payload(normalized),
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
            "api": api_name,
            "input": _input_payload(normalized),
            "data": None,
            "quota": quota_block,
            "source": "api",
            "fetched_at": now_iso(),
            "warnings": warnings,
            "message": info.message or "該当するデータがありません。",
            "jplatpat_url": None,
        }

    raw_data = data_model.model_validate(result.data or {}).model_dump()
    payload = _build_success_payload(
        api_name=api_name,
        normalized=normalized,
        raw_data=raw_data,
        enrich=enrich,
        quota_block=quota_block,
        source="api",
        fetched_at=now_iso(),
        warnings=warnings,
        suggest_jpp_fixed_address=suggest_jpp_fixed_address,
    )

    # messageやenrich後のdataではなく、生データ（raw_data）だけをキャッシュする。
    # enrich／_success_messageのロジックを変更しても、次回取得時に最新ロジックで
    # 作り直されるようにするため（docs/DECISIONS.md参照）。
    await quota.set_cache(
        api_name, normalized.normalized, {"raw_data": raw_data, "quota": quota_block}
    )
    return payload
