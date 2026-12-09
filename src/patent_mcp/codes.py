"""特許庁APIのコード表（SPEC.md 3.5）。

レスポンス中のコード値を、可能な範囲で「コード＋名称」に変換するための
補助テーブル。元の値は呼び出し側で必ず残すこと（このモジュールは変換のみ行う）。
"""

from __future__ import annotations

# 番号種別
NUMBER_TYPE: dict[str, str] = {
    "01": "出願番号",
    "02": "公開番号",
    "03": "公表番号",
    "04": "再公表番号",
    "05": "公告番号",
    "06": "登録番号",
    "07": "審判番号",
    "08": "出訴事件番号",
    "09": "優先権主張国・番号",
    "10": "国際出願番号",
    "11": "国際公開番号",
    "12": "国際登録番号",
    "90": "庁内整理番号",
}

# 書類実体有無
DOCUMENT_EXISTENCE: dict[str, str] = {
    "0": "無し",
    "1": "有り",
}

# 書類識別
DOCUMENT_SEPARATOR: dict[str, str] = {
    "": "なし",
    "S": "書誌",
    "L": "請求の範囲",
    "M": "明細書",
    "H": "配列表",
    "Z": "図面",
    "Y": "要約書",
    "T": "添付書類",
    "G": "原データ",
    "K": "起案書",
    "C": "庁内書類",
    "N": "非構造化書類",
}

# IB書類フラグ
IB_DOCUMENT_FLAG: dict[str, str] = {
    "0": "DO出願以外",
    "1": "DO出願",
}

# 出願人・代理人識別
APPLICANT_ATTORNEY_CLASS: dict[str, str] = {
    "1": "出願人",
    "2": "代理人",
}


def code_name(table: dict[str, str], value: str) -> str | None:
    """コード値から名称を引く。未知の値は None（変換しない）。"""
    return table.get(value)
