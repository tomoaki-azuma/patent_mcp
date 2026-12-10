"""documentCode（中間書類コード）マスタの参照（SPEC.md 3.5、docs/DECISIONS.md参照）。

出願番号等のコード表（`codes.py`）とは異なり、documentCodeは約1,357件と件数が
多いため、Pythonの辞書リテラルではなく読み取り専用のSQLite
（`data/document_codes.sqlite`、`scripts/build_document_codes_db.py`で
`data/document_codes.csv`から生成）で保持する。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

_DB_PATH = Path(__file__).parent / "data" / "document_codes.sqlite"

_connection: sqlite3.Connection | None = None


def _get_connection() -> sqlite3.Connection:
    global _connection
    if _connection is None:
        conn = sqlite3.connect(f"file:{_DB_PATH}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _connection = conn
    return _connection


def get_document_code_name(code: str | None) -> str | None:
    """documentCodeの値から書類名を引く。未知の値はNone（変換しない）。"""
    if not code:
        return None
    conn = _get_connection()
    row = conn.execute(
        "SELECT description FROM document_codes WHERE code = ?", (code,)
    ).fetchone()
    return row["description"] if row else None
