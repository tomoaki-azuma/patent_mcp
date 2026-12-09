"""特許庁APIのHTTPステータス／APIステータスコードの対応表とエラー判定。

SPEC.md 3.4, 3.5.1, 5章 に対応する。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ErrorKind(StrEnum):
    """利用者向けメッセージの種類（SPEC.md 5.1 の区分に対応）。"""

    VALIDATION = "validation"  # 入力バリデーションエラー（APIを呼ばない）
    NO_DATA = "no_data"  # 107/108：該当データなし（エラーではなく正常）
    OUT_OF_SCOPE = "out_of_scope"  # 111：提供対象外
    QUOTA_EXCEEDED = "quota_exceeded"  # 203：アクセス上限超過
    INPUT_ERROR = "input_error"  # 204/208/400：入力エラー
    AUTH_INVALID_TOKEN = "auth_invalid_token"  # 210：無効なトークン
    AUTH_INVALID_CREDENTIALS = "auth_invalid_credentials"  # 212：無効な認証情報
    URL_ERROR = "url_error"  # 301：URL誤り
    TRANSIENT = "transient"  # 302/303/5xx：一時障害（リトライ対象）
    SERVER_ERROR = "server_error"  # 999：サーバー障害
    NETWORK_ERROR = "network_error"  # 通信エラー（タイムアウト・接続失敗）
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ApiStatusInfo:
    message: str
    kind: ErrorKind
    retryable: bool = False


# SPEC.md 3.4：APIステータスコード
API_STATUS_TABLE: dict[str, ApiStatusInfo] = {
    "100": ApiStatusInfo("", ErrorKind.UNKNOWN),  # 正常
    "107": ApiStatusInfo("該当するデータがありません。", ErrorKind.NO_DATA),
    "108": ApiStatusInfo("該当する書類実体がありません。", ErrorKind.NO_DATA),
    "111": ApiStatusInfo(
        "提供対象外の案件番号のため取得できませんでした。（平成・令和以外）",
        ErrorKind.OUT_OF_SCOPE,
    ),
    "203": ApiStatusInfo(
        "1日のアクセス上限を超過したため閲覧を制限します。", ErrorKind.QUOTA_EXCEEDED
    ),
    "204": ApiStatusInfo("パラメーターの入力された値に問題があります。", ErrorKind.INPUT_ERROR),
    "208": ApiStatusInfo(
        "「タブ文字、,、:、|」の文字は利用できません。", ErrorKind.INPUT_ERROR
    ),
    "210": ApiStatusInfo("無効なトークンです。", ErrorKind.AUTH_INVALID_TOKEN),
    "212": ApiStatusInfo("無効な認証情報です。", ErrorKind.AUTH_INVALID_CREDENTIALS),
    "301": ApiStatusInfo(
        "指定された特許情報取得APIのURLは存在しません。", ErrorKind.URL_ERROR
    ),
    "302": ApiStatusInfo(
        "処理が時間内に終了しないため、タイムアウトになりました。",
        ErrorKind.TRANSIENT,
        retryable=True,
    ),
    "303": ApiStatusInfo("アクセスが集中しています。", ErrorKind.TRANSIENT, retryable=True),
    "400": ApiStatusInfo("無効なリクエストです。", ErrorKind.INPUT_ERROR),
    "999": ApiStatusInfo("想定外のエラーが発生しました。", ErrorKind.SERVER_ERROR),
}

# 107/108 はエラーではなく「正常・該当データなし」として扱う
NO_DATA_STATUS_CODES: frozenset[str] = frozenset({"107", "108"})

# SPEC.md 3.5.1：HTTPステータス → 返り得るAPIステータスコード
HTTP_STATUS_API_CODES: dict[int, frozenset[str]] = {
    200: frozenset({"100", "107", "203", "208", "999"}),
    401: frozenset({"210"}),
    429: frozenset({"303"}),
    500: frozenset({"999"}),
    504: frozenset({"302", "999"}),
}

# リトライ対象のHTTPステータス（5.2：302/303/5xx/通信エラーに相当）
RETRYABLE_HTTP_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})

HTTP_STATUS_GENERIC_MESSAGE = "特許庁APIでエラーが発生しました（HTTP {status}）。"
NETWORK_ERROR_MESSAGE = "特許庁APIに接続できませんでした。"


@dataclass
class ToolError:
    """7.4 の `error` フィールドに対応する内部表現。"""

    message: str
    kind: ErrorKind
    http_status: int | None = None
    api_status_code: str | None = None
    retryable: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "http_status": self.http_status,
            "api_status_code": self.api_status_code,
            "kind": self.kind.value,
        }


def api_status_info(status_code: str) -> ApiStatusInfo:
    """未知のstatusCodeでも例外にせず、999相当の汎用情報を返す。"""
    return API_STATUS_TABLE.get(
        status_code,
        ApiStatusInfo("想定外のエラーが発生しました。", ErrorKind.UNKNOWN),
    )


def classify_http_error(http_status: int, api_status_code: str | None) -> ToolError:
    """HTTPステータスが200以外の場合のエラー分類（5.1-2）。"""
    base_message = HTTP_STATUS_GENERIC_MESSAGE.format(status=http_status)
    if api_status_code and api_status_code in API_STATUS_TABLE:
        info = api_status_info(api_status_code)
        message = f"{base_message} {info.message}".strip()
        return ToolError(
            message=message,
            kind=info.kind,
            http_status=http_status,
            api_status_code=api_status_code,
            retryable=info.retryable or http_status in RETRYABLE_HTTP_STATUS,
        )
    return ToolError(
        message=base_message,
        kind=ErrorKind.UNKNOWN,
        http_status=http_status,
        api_status_code=api_status_code,
        retryable=http_status in RETRYABLE_HTTP_STATUS,
    )


def classify_api_status(http_status: int, status_code: str) -> ToolError:
    """HTTP 200だが statusCode != "100" の場合のエラー分類（5.1-3）。"""
    info = api_status_info(status_code)
    return ToolError(
        message=info.message,
        kind=info.kind,
        http_status=http_status,
        api_status_code=status_code,
        retryable=info.retryable,
    )


def network_error() -> ToolError:
    """通信エラー（タイムアウト・接続失敗）。"""
    return ToolError(
        message=NETWORK_ERROR_MESSAGE,
        kind=ErrorKind.NETWORK_ERROR,
        retryable=True,
    )
