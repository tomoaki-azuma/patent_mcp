# 未確定事項・判断の記録

SPEC.md 10章「未確定事項」に対する確認結果、および仕様と食い違う判断をここに記録する。

---

## 1. トークンの有効期限・refresh手順

**確認先**：https://www.rise-pat.com/posts/sdjcqrhzo （2026-12-08 WebFetchで確認。ユーザー了承済み）

- アクセストークンの有効期限：**発行から1時間**。この間はアクセストークンでAPIを呼べる。
- リフレッシュトークンの有効期限：**発行から8時間**。アクセストークン失効後も、この8時間の間はリフレッシュトークンを使えばユーザー認証（username/password）なしで新しいアクセストークンを再取得できる。
- トークン取得リクエスト：
  - `Content-Type: application/x-www-form-urlencoded`
  - Body：`grant_type`, `username`, `password`（初回） / リフレッシュ時は `grant_type=refresh_token&refresh_token=...` を想定（記事に明記はないが一般的なOAuth2 passwordグラントの形式に準拠。実際のレスポンス項目名はSwagger/実疎通で最終確認する）
  - 記事はより詳細な情報として「特許情報取得APIの利用の手引きv1.2.pdf」を参照するよう案内しているが、本文中には詳細な記載がなかった。

**実装への反映（auth.py）**：
- アクセストークンは取得時刻から50分（安全マージン）でメモリキャッシュを失効させ、先行して更新する。
- リフレッシュトークンは取得から7.5時間（安全マージン）で失効扱いにし、それを過ぎたら再ログイン（username/password）する。
- 実際のトークンレスポンスの項目名・有効期限の数値がSwagger定義や実疎通確認で異なることが分かった場合は、本ファイルを更新する。

**未解決の点**：リフレッシュトークンが「8時間」なのは初回発行からの絶対時間か、最後のリフレッシュからの相対時間かは記事から判別できない。安全側（絶対時間）に倒して実装する。実疎通確認（タスク12）で挙動を確認できれば追記する。

---

## 1.5. `.env.example` のインラインコメント（SPEC.md 9.1 からの変更）

**事象**：SPEC.md 9.1 の `.env.example` 例では
`MCP_AUTH_TOKENS=          # LAN内クライアント用。カンマ区切りで利用者ごとに発行`
のように、値の後ろにインラインコメント（`# ...`）を置いている。

**問題**：Docker の `docker run --env-file` / `docker-compose` の `env_file` は、
`KEY=value` の後ろに続く `# comment` を**コメントとして解釈せず、値の一部として読み込む**
（`python-dotenv` とは挙動が異なる）。実際に Docker コンテナで検証したところ、
`MCP_AUTH_TOKENS` にコメント文字列込みの値が入り、意図せず認証が有効化されて
MCP サーバーに接続できなくなる（401 Unauthorized）ことを確認した。

**対応**：`.env.example` はコメントを必ず変数の行とは別の行（前の行）に置く形式に変更する。
値の末尾にインラインコメントを置かない。SPEC.md 9.1 の例示とは異なるが、Docker環境での
実際の動作を優先した。

---

## 2. 開発・実行環境

- パッケージ管理は `uv`（SPEC.md通り）。公式インストーラでこのマシンにインストール済み（2026-12-08、ユーザー了承済み）。
- Python 3.12.16 を `uv python install` で導入し、`.python-version` で固定。
- このマシン（`/home/tomoro/dev/patent_mcp`。リネーム前は `/home/tomoro/dev/jpo-patent-mcp`）はSPEC.md 2章の「LAN内Ubuntu本番ホスト」である（ユーザー確認済み）。そのため Phase 1 では docker compose の起動・ポート8000での動作確認までこの場で行う。

---

## 3. 実API疎通確認（タスク12）について

- ユーザーは `.env` の実認証情報（JPO_USERNAME/PASSWORD、JPO_TOKEN_URL）を既に保有している。
- 実装完了後、ユーザーが `.env` に値を入力し、その後明示的な了承を得てから1件だけ実APIを呼び出して疎通確認する（SPEC.md 8章タスク12の方針通り）。

---

## 4. プロジェクト名・リポジトリ名の変更（jpo-patent-mcp → patent_mcp）

**日付**：2026-12-09

**事象**：ユーザーから、JPO（特許庁）以外の外国特許庁APIも将来対応したいという方針が示され、
リポジトリ・ディレクトリ名を `jpo-patent-mcp` から `patent_mcp` に変更した。

**変更内容**：
- ディレクトリ：`/home/tomoro/dev/jpo-patent-mcp` → `/home/tomoro/dev/patent_mcp`
- Pythonパッケージ：`src/jpo_mcp/` → `src/patent_mcp/`（import文、`pyproject.toml` の
  `project.name`・`project.scripts`・`tool.uv.build-backend.module-name` も合わせて変更）
- Docker：イメージ名・docker-composeのサービス名を `patent_mcp`、ボリューム名を
  `jpo_data` → `patent_mcp_data` に変更
- FastMCPサーバーの表示名、ロガー名も `patent_mcp` に統一
- Dockerfile内のLinuxユーザー名 `jpo` → `app`（プロジェクト名と無関係なOSユーザー名のため汎用化）
- `docs/SPEC.md` のディレクトリ構成例（2.1節）のパス表記のみ更新。本文の仕様（Phase 1は
  特許庁(JPO)のappprogressのみ対応という内容）自体は変更していない
- `README.md`・`CLAUDE.md` のプロジェクト名表記を更新

**変更しなかったもの**：
- `.env.example` の `JPO_API_BASE_URL`／`JPO_TOKEN_URL`／`JPO_USERNAME`／`JPO_PASSWORD` の
  変数名はそのまま維持。これは特許庁(JPO)固有の認証情報を指す変数であり、将来他国APIを
  追加する際は `EPO_*`／`USPTO_*` のように国・機関ごとに接頭辞を分けて追加していく設計の方が
  自然なため。
- 関数・変数レベルでJPO固有の処理を指す識別子（`jpo_client`、`jpo_api_base_url`、
  `JpoApiClient` クラス名等）は変更していない。これらは「特許庁(JPO)のAPIを呼ぶクライアント」
  という実体を正しく表す名前であり、プロジェクト名のリネームとは独立した命名。多国対応を
  本格的に設計する際（Phase 2以降）に、各国APIクライアントの共通化・命名規則を改めて検討する。

**未対応**：多国特許庁API対応のための設計（共通インターフェース、`apis/` 配下の国別構成等）は
今回のリネームの範囲外。着手時に別途SPEC.mdの改訂を行う。

---

## 6. app_progress_simple のSwagger定義取得（Phase 2着手時）

**日付**：2026-12-09

**経緯**：`docs/SPEC.md` には app_progress_simple の項目定義が転記されていなかった
（Phase 1着手時点ではapp_progressのみ必要だったため）。Phase 2着手にあたり、ユーザーの
了承を得て、ClaudeがChromeブラウザでSwagger UI（`https://ip-data.jpo.go.jp/api_guide/api_reference.html`）
を開き、`window.ui.specSelectors.specJson().toJS()` を実行して
`/patent/v1/app_progress_simple/{出願番号}` の定義を抽出した。生のレスポンススキーマJSONは
`docs/openapi/app_progress_simple_response_schema.json` に保存し、転記した内容は
`docs/SPEC.md` 3.8節に記載した。

**発見した食い違い**：Swaggerスキーマ上、`documentSeparator`のpatternが`^[0-9]{1}$`
（数字1桁）、`documentCode`のpatternが`^[0-9]{7}$`（数字7桁）となっている。しかし
app_progress（通常版）の実API疎通確認（本書1章関連、出願番号`JP2016182538`）では、
`documentSeparator`は`S`/`Z`/`M`/`L`/`Y`/`K`/`C`等の英字、`documentCode`は`A63`/`A131`等の
英数字混在だった。両APIは同一の特許庁内部データ（書類一覧）を参照しているはずなので、
Swagger側のpattern記述がコピー&ペースト等で誤っている可能性が高いと判断した。
**対応**：app_progress_simpleの実装でも、app_progressと同じコード表
（`codes.py`のDOCUMENT_SEPARATOR）を適用する。documentCodeは今まで通り変換しない。

**確認結果（2026-12-09、実API疎通確認）**：出願番号`JP2016182538`で
`get_patent_progress_simple`を実際に呼び出し、確定した。`documentSeparator`は
`S`（書誌）／`Z`（図面）／`M`（明細書）／`L`（請求の範囲）／`Y`（要約書）／
`K`（起案書）／`C`（庁内書類）の英字、`documentCode`は`A63`／`A131`／`A02`等の
英数字混在で、app_progressと完全に同じ形式だった。Swaggerスキーマの
`^[0-9]{1}$`／`^[0-9]{7}$`という記述は誤り（JPO側のドキュメント生成時の
コピー&ペースト等のミスと推測）と確定した。実装（`codes.py`のDOCUMENT_SEPARATOR
をそのまま適用）は変更不要。

---

## 8. cite_doc_info のSwaggerスキーマ上の疑問点（Phase 2）

**日付**：2026-12-09

**事象**：`cite_doc_info`のSwaggerスキーマ（`docs/openapi/cite_doc_info_response_schema.json`）
では、`patentDoc`／`nonPatentDoc`が配列ではなく単一オブジェクトとして定義されている。
しかし実際の特許出願には通常複数の引用文献が存在するのが一般的であり、
app_progress_simpleで見つかったSwaggerのpattern記述の誤り（6章参照）の前例もあるため、
実際には配列で返ってくる可能性がある。

**確認結果（2026-12-09、実API疎通確認）**：出願番号`JP2016182538`で`get_cite_doc_info`を
実際に呼び出したところ、`patentDoc`／`nonPatentDoc`は**配列**で返ってきた（Pydanticモデルを
単一オブジェクトとして定義していたため最初はバリデーションエラーになり、この場で発覚した）。
Swaggerスキーマの単一オブジェクト定義は誤りと確定し、`apis/cite_doc_info.py`の
`CiteDocInfoData`を`patentDoc: list[...]`／`nonPatentDoc: list[...]`に修正した。

**未確定事項（コード表未入手）**：`citationType`（コード表07010）、`documentType`
（コード表07060）、`issueCountryCd`（コード表07070）、`issueDateType`（コード表07080）は
`codes.py`に該当するコード表を持っていないため、`*_name`への変換を行わず元の値のまま返す。

---

## 7. 未解決（今後確認）

| # | 事項 | 状況 |
|---|---|---|
| 2 | `erasureIdentifier`／`nationalPriorityLawCd` のコード値の意味 | 未確認。元の値をそのまま返し、変換しない（SPEC.md 3.7の方針通り） |
| 3 | 旧形式の国際出願番号・国際公開番号がAPIで通るか | Phase 1では関数と単体テストまで。1-14実装時（Phase 2以降）に確認 |
| 4 | 残回数がリセットされる時刻（JST 0時） | SPEC.mdの想定通りJST 0時として実装。実際の挙動は運用で確認 |
| 7 | cite_doc_infoのコード表07010／07020／07060／07070／07080の意味 | 未入手。元の値をそのまま返す |

（解決済み：app_progress_simpleの`documentSeparator`／`documentCode`は6章の通り2026-12-09に実API疎通確認で確定。
cite_doc_infoの`patentDoc`／`nonPatentDoc`が配列であることも8章の通り2026-12-09に実API疎通確認で確定）
