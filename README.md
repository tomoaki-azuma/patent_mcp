# patent_mcp

日本語 | [English](README.en.md)

各国特許庁の特許情報取得APIをMCPツールとして提供するサーバー。
Phase 1 では特許庁（JPO）「特許情報取得API」の国内特許情報取得API（特許出願に関する情報）を、
事務所内 Claude Desktop / Claude Code から利用できるようにする。他国特許庁のAPI対応は今後追加予定。

実装済みのツールは以下の15個。

- `get_patent_progress`：特許経過情報取得API（`app_progress`。Phase 1）
- `get_patent_progress_simple`：シンプル版特許経過情報取得API（`app_progress_simple`。Phase 2）。
  優先権基礎情報・原出願情報・分割出願群の情報を含まない点のみ `get_patent_progress` と異なる
- `get_divisional_app_info`：特許分割出願情報取得API（`divisional_app_info`。Phase 2）。
  原出願情報・分割出願群情報のみを返す（1日の上限は60回と他APIより少ない）
- `get_priority_right_app_info`：特許優先基礎出願情報取得API（`priority_right_app_info`。Phase 2）。
  優先権基礎情報のみを返す（1日の上限は60回）
- `get_case_number_reference`：特許番号参照API（`case_number_reference`。Phase 2）。
  出願番号・公開/公表番号・登録番号のいずれか1つから、他の番号種別を相互参照する
  （1日の上限は100回）
- `get_cite_doc_info`：特許引用文献情報取得API（`cite_doc_info`。Phase 2）。
  審査で引用された特許文献・非特許文献の情報のみを返す（1日の上限は100回）
- `get_registration_info`：特許登録情報取得API（`registration_info`。Phase 2）。
  権利者、存続期間満了日、年金の納付状況、抹消の有無を返す（1日の上限は400回）
- `get_applicant_name`：特許申請人氏名・名称取得API（`applicant_attorney_cd`。Phase 2）。
  申請人コードから、出願人・代理人の氏名・名称を調べる（1日の上限は400回）
- `get_applicant_code`：特許申請人コード取得API（`applicant_attorney`。Phase 2）。
  氏名・名称（完全一致）から申請人コードを調べる（1日の上限は400回）
- `get_jpp_fixed_address`：特許J-PlatPat固定アドレス取得API（`jpp_fixed_address`。Phase 2）。
  J-PlatPat上の案件ページのURLを1つ返す（1日の上限は400回）
- `get_pct_national_phase_application_number`：特許PCT出願の日本国内移行後の出願番号取得API
  （`pct_national_phase_application_number`。Phase 2）。国際出願番号・国際公開番号から
  日本国内移行後の出願番号を取得する（1日の上限は400回）
- `get_application_documents`：特許申請書類取得API（`app_doc_cont_opinion_amendment`。Phase 3）。
  意見書・手続補正書の一覧と本文を返す（1日の上限は200回）。取得したZipは `FILES_DIR`
  （既定 `/data/files`）に保存される。自動削除はしない
- `get_dispatched_documents`：特許発送書類取得API（`app_doc_cont_refusal_reason_decision`。Phase 3）。
  拒絶理由通知書・特許査定・拒絶査定・補正の却下の決定の一覧と本文を返す（1日の上限は200回）。
  保存先は `get_application_documents` と同じ
- `normalize_patent_number`：出願番号等の正規化（API呼び出しなし）
- `get_api_quota_status`：アクセス上限・残回数の確認（API呼び出しなし）

詳細な仕様は [`docs/SPEC.md`](docs/SPEC.md)、仕様と異なる判断・未確定事項の記録は
[`docs/DECISIONS.md`](docs/DECISIONS.md) を参照。ツール・返却項目・コード表の一覧は
[`docs/api_reference.html`](docs/api_reference.html)（[英語版](docs/api_reference.en.html)）にある
（ダウンロードしてブラウザで開く）。

---

## 1. 起動手順

### 1.1 事前準備

```bash
# uv のインストール（未インストールの場合）
curl -LsSf https://astral.sh/uv/install.sh | sh

# リポジトリを配置した後
cd patent_mcp
cp .env.example .env
```

`.env` を編集し、以下を設定する。

| 変数 | 内容 |
|---|---|
| `JPO_TOKEN_URL` | 特許庁から通知されるトークン取得エンドポイント |
| `JPO_USERNAME` / `JPO_PASSWORD` | 特許庁APIの利用者認証情報 |
| `MCP_AUTH_TOKENS` | LAN内クライアント用のBearerトークン（カンマ区切り、利用者ごとに発行） |

> **注意**：`.env` の各変数にインラインコメント（`KEY=value # comment`）を付けないこと。
> Docker の `env_file` 読み込みはインラインコメントを値の一部として読み込んでしまう
> （詳細は `docs/DECISIONS.md` 1.5章）。コメントは変数の前の行に書く。

`MCP_AUTH_TOKENS` を空にすると、MCPサーバーは認証なしで起動する（起動ログに警告が出る）。
LAN内であっても、事務所の複数端末からアクセスする運用では必ずトークンを発行すること。
トークンは `openssl rand -hex 32` などで作る。起動後に `.env` を変更したときは
`docker compose up -d` で反映する（`docker compose restart` では反映されない）。

### 1.2 Docker での起動

```bash
docker compose build
docker compose up -d
docker compose logs -f
```

- データ（アクセス回数・キャッシュ）は名前付きボリューム `patent_mcp_data`（コンテナ内 `/data`）に保存される。
- ヘルスチェック：`http://<server-ip>:8000/health`（MCP認証を経由しない）。
- 再起動方針：`restart: unless-stopped`。

### 1.3 接続元の制限

標準の設定では、ポート8000はネットワーク内のほかのPCからも接続できる。事務所のネットワーク
以外から接続できないように、MCPサーバーを動かすPCのファイアウォール等で制限すること。Phase 1 はLAN内のHTTPのみ対応。HTTPS化（Caddy等の
リバースプロキシ）はPhase 2で検討する。

---

## 2. Claude Desktop からの接続

`claude_desktop_config.json` に以下を追加する（`mcp-remote` を使用）。

```json
{
  "mcpServers": {
    "patent-mcp": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote", "http://<server-ip>:8000/mcp",
        "--header", "Authorization:${AUTH_HEADER}",
        "--allow-http"
      ],
      "env": { "AUTH_HEADER": "Bearer <自分に発行されたトークン>" }
    }
  }
}
```

- `<server-ip>` はMCPサーバーを動かしているPCのIPアドレスに置き換える
  （同じPCから接続する場合は `localhost`）。
- `AUTH_HEADER` には `Bearer`、半角の空白1つ、トークンの順に書く。Windowsでは空白を含む引数が
  正しく渡らないことがあるため、空白を含む値は `args` ではなく `env` に書く。
- 設定を保存したら、Claude Desktopを完全に終了して開き直す。
- `--allow-http` はHTTP（非TLS）接続を許可するフラグ。`mcp-remote` の最新版で
  引数が変わっている場合があるため、`npx -y mcp-remote --help` で確認すること。
- `MCP_AUTH_TOKENS` を空にして認証なしで運用している場合は `--header` 行を削除してよい
  （推奨しない）。

### 接続できないとき

Claude Desktopのログに `Dynamic Client Registration rejected (HTTP 404)` と出るときは、
トークンがサーバーの `MCP_AUTH_TOKENS` と一致していない可能性が高い。トークンの写し間違いのほか、
`Bearer` の抜けや重複、空白が2つ入っていないかを確認する。

トークンが正しいかは、WindowsのPowerShellで次のように確かめられる。1行ずつ実行し、入力待ちに
なったらトークンだけ（`Bearer` なし）を貼り付ける。

```powershell
$t = Read-Host "token"
curl.exe -s -m 5 -o NUL -w "%{http_code}" -H "Authorization: Bearer $t" http://<server-ip>:8000/mcp
```

| 表示 | 意味 |
|---|---|
| `400` | トークンは正しい（認証は通っている）。設定ファイルの書き方を見直す |
| `401` | トークンが違う |
| `000` | サーバーに届いていない。IPアドレス、サーバーの起動状態、ファイアウォールを確認する |

## 3. Claude Code からの接続

```bash
claude mcp add --transport http patent-mcp http://<server-ip>:8000/mcp \
  --header "Authorization: Bearer <自分に発行されたトークン>"
```

---

## 4. 開発・テスト

```bash
uv sync
uv run pytest
```

- 実際の特許庁APIは呼ばない（`respx` でHTTP通信をモックする。`CLAUDE.md` の方針）。
- `numbers.py`（番号正規化）は `docs/SPEC.md` 4章の表を網羅的にテストしている。
- `client.py` は、正常系・107（該当データなし）・203（アクセス上限超過）・
  401+210（トークン無効→再取得）・429+303・500+999・504+302・通信エラーの
  各シナリオをテストしている。

ローカルでサーバーを起動する場合：

```bash
uv run patent_mcp
```

---

## 5. 運用上の注意

- **アクセス回数**：`app_progress` の1日の上限は800回（事務所全体で共有）。
  上限に達すると `get_patent_progress` はAPIを呼ばずにエラーを返す。
  `get_api_quota_status` で本日の使用数・上限・APIが最後に返した残回数を確認できる。
- **キャッシュ**：同じ出願番号への問い合わせは既定24時間キャッシュされる
  （`CACHE_TTL_HOURS` で変更可能）。最新情報が必要な場合は `force_refresh=true` を指定する。
- **ログ**：誰がどの出願番号を照会したかは、MCPサーバーのログに利用者ID
  （`MCP_AUTH_TOKENS` の各トークンに割り当てた `user1`, `user2`, ... という匿名ID）
  と出願番号で記録される。実際のトークン文字列はログに出力しない。
- **実APIでの疎通確認**：アクセス回数を消費するため、実行前に必ずユーザーの了承を得ること
  （`docs/SPEC.md` 8章タスク12）。

---

## 6. Phase 2 以降

Phase 1 は特許経過情報取得API（`app_progress`）のみ対応。シンプル版特許経過情報、
特許分割出願情報などのJSON系APIはPhase 2、Zip内XML系APIはPhase 3で対応する
（特許申請書類・特許発送書類は実装済み。特許拒絶理由通知書取得APIは、特許発送書類と内容が重なるため対象外）（`docs/SPEC.md` 11章）。着手順はユーザーの指示を待つ。

---

## 7. ライセンス・出典・免責

### ライセンス

本リポジトリのソースコードは [MIT License](LICENSE) で公開している。

### 特許庁由来のデータ

以下は特許庁が公開している資料をもとに作成したものであり、MIT License の対象外とする。
利用にあたっては、出典元である特許庁の利用規約に従うこと。

- `src/patent_mcp/data/document_codes.csv` / `document_codes.sqlite`：
  特許庁のコード表（第Ⅲ章コード表 C0840・C0860、出願マスタのコード表 01640）から
  抽出・整形した中間書類コード
- `src/patent_mcp/codes.py` のコード表：特許情報取得APIのコード表をもとにしたもの
- `docs/openapi/` のレスポンススキーマ、`docs/JSON項目定義.md`、`docs/api_reference.html`（英語版を含む）の
  項目定義・コード表：特許情報取得APIの仕様をもとにしたもの
- `docs/xml_spec/` のDTD・XMLタグ構造仕様書：特許庁が公開している意見書・手続補正書・
  発送書類（拒絶理由通知書、査定等）の資料をそのまま収録したもの
- `docs/` 直下のPDF（API一覧、各マスタのコード表）：特許庁の資料をそのまま収録したもの

### 免責

- 本ソフトウェアは個人が開発した非公式のツールであり、特許庁とは関係がない。
- 特許情報取得APIを利用するには、利用者自身が特許庁に利用登録をし、認証情報を取得する必要がある。
  APIの利用条件（アクセス回数の上限等）は特許庁の定めに従うこと。
- 取得した情報の正確性は保証しない。重要な判断の前には、J-PlatPat等の公式情報で確認すること。

### コントリビューション

Pull Request・Issue は受け付けていない。
