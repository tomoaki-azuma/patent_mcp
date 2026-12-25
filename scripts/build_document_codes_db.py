"""documentCode（中間書類コード）マスタのSQLiteを生成するビルドスクリプト。

データ出典：ユーザー提供の`docs/第Ⅲ章コード表(C0010-C1570).pdf`、コードINDEX
C0840（中間コード・審査）／C0860（中間コード・登録）。一部は`docs/4-01コード表.pdf`の
コードINDEX 01640（中間コード・出願マスタ）で補完した。詳細はdocs/DECISIONS.md参照。

`src/patent_mcp/data/document_codes.csv`（人間が読めるソース。コード表PDFから
pdftotext + 正規表現で抽出・整形したもの）を元に、`src/patent_mcp/data/
document_codes.sqlite`（アプリが参照する読み取り専用DB）を生成する。
CSVを更新した場合は `uv run python scripts/build_document_codes_db.py` を
再実行してsqliteを作り直すこと。
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "src" / "patent_mcp" / "data"
CSV_PATH = DATA_DIR / "document_codes.csv"
DB_PATH = DATA_DIR / "document_codes.sqlite"


def main() -> None:
    with CSV_PATH.open(encoding="utf-8") as f:
        rows = [
            (
                row["code"],
                row["description"],
                row["category"],
                row["source_index"],
                int(row["applies_to_patent"]),
            )
            for row in csv.DictReader(f)
        ]

    DB_PATH.unlink(missing_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE document_codes (
                code TEXT PRIMARY KEY,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                source_index TEXT NOT NULL,
                applies_to_patent INTEGER NOT NULL
            )
            """
        )
        conn.executemany("INSERT INTO document_codes VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()

    print(f"書き込み完了：{len(rows)}件 → {DB_PATH}")


if __name__ == "__main__":
    main()
