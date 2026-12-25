# 特許庁 特許情報取得API MCPサーバー 実装仕様書（Phase 1）

> この文書は Claude Code への最初の実装指示書です。上から順に読み、「8. Phase 1 実装タスク」を実行してください。
> 不明点・仕様の食い違いは推測で埋めず、「10. 未確定事項」に従って確認・記録してください。

---

## 0. 着手前の確認事項（重要）

1. **app_progress のレスポンス形式は JSON（UTF-8）**
   API一覧（`docs/20260302_API一覧.pdf`）と Swagger 定義の両方で確認済み。XML が返るのは 1-8〜1-10（Zip内XML）のみ。
   → **Phase 1 は app_progress（JSONレスポンス）を実装する。** Zip内XMLを返すAPIは Phase 3 で扱う。
2. **API仕様書（Swagger）** `https://ip-data.jpo.go.jp/api_guide/api_reference.html` は JavaScript で描画される Swagger UI。
   app_progress の入出力定義は、ブラウザで描画した Swagger 定義から抽出して **本書の 3.7 に転記済み**。
   全APIの定義を手元に置きたい場合は、ブラウザでページを開き、開発者ツールのコンソールで
   `copy(JSON.stringify(window.ui.specSelectors.specJson().toJS(), null, 2))` を実行してクリップボードにコピーし、`docs/openapi/jpo_api.json` として保存する（この作業はユーザーが行う）。
3. **アクセス上限超過（203）や該当データなし（107）は HTTP 200 で返る。**
   HTTPステータスだけで判定すると見逃すので、**HTTP 200 の場合も必ず `statusCode` を確認する**（5章）。
4. アクセス用トークンについてはhttps://www.rise-pat.com/posts/sdjcqrhzoの記事を参照のこと

---

## 1. 目的

特許庁「特許情報取得API」のうち **国内特許情報取得API（特許出願に関する情報）** を MCP ツールとして提供し、事務所内の Claude Desktop から出願経過等を照会できるようにする。

- 対象：特許（1-1〜1-14。ただし 1-10 特許拒絶理由通知書取得APIを除く）のみ。意匠・商標・OPD は対象外。
- Phase 1：**特許経過情報取得API `app_progress/{出願番号}`** のみ実装。
- 以降のAPIはユーザーが順次指定する。

---

## 2. アーキテクチャ

```
[各PC: Claude Desktop] --(mcp-remote / Streamable HTTP, Bearer認証)--> 
[MCPサーバー: Docker コンテナ (FastMCP, :8000/mcp)] --(HTTPS, Bearer access_token)--> 
[特許庁 API https://ip-data.jpo.go.jp/api/patent/v1/...]
```

| 項目 | 内容 |
|---|---|
| 言語 | Python 3.12 |
| MCPフレームワーク | FastMCP（最新安定版。バージョンを `pyproject.toml` で固定） |
| HTTPクライアント | httpx（async） |
| トランスポート | Streamable HTTP（`/mcp`） |
| 実行環境 | Docker（docker compose） |
| パッケージ管理 | uv |
| 秘密情報 | MCPサーバーを動かすPCの `.env` のみに置く。イメージ・リポジトリには含めない |
| クライアント | Claude Desktop（`mcp-remote` 経由でHTTP接続）、Claude Code（`--transport http`） |

### 2.1 ディレクトリ構成

```
patent_mcp/
├── docs/
│   ├── SPEC.md                    # 本書
│   ├── 20260302_API一覧.pdf        # アクセス上限の根拠資料
│   ├── openapi/                   # Swagger定義（取得して保存）
│   └── DECISIONS.md               # 未確定事項・判断の記録
├── src/patent_mcp/
│   ├── server.py                  # FastMCPエントリポイント・ツール定義
│   ├── config.py                  # 設定（.env読み込み、pydantic-settings）
│   ├── auth.py                    # 特許庁APIのトークン取得・更新
│   ├── client.py                  # 特許庁API呼び出し共通処理
│   ├── numbers.py                 # 番号の正規化・和暦→西暦変換・バリデーション
│   ├── errors.py                  # HTTPステータス／APIステータスコード → メッセージ
│   ├── quota.py                   # アクセス上限・残回数の管理
│   ├── codes.py                   # コード表（番号種別等）
│   └── apis/
│       └── patent_progress.py     # app_progress
├── tests/
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .dockerignore                  # .env を必ず含める
└── pyproject.toml
```

---

## 3. 特許庁APIの共通仕様（判明分）

### 3.1 エンドポイント

- ベースURL：`https://ip-data.jpo.go.jp/api/patent/v1`
- 特許経過情報：`GET /app_progress/{出願番号}`
- 出願番号の形式：**西暦4桁＋年間通番6桁の10桁**（例：`2020008423`）

### 3.2 認証

- トークン取得：`POST {JPO_TOKEN_URL}`（パスは特許庁から利用者に通知されるもの。`.env` で指定）
  - Header：`Content-Type: application/x-www-form-urlencoded`
  - Body：`grant_type=password&username=...&password=...`
  - Response：`access_token`, `refresh_token`（ほかに有効期限の項目があれば利用）
- API呼び出し：`Authorization: Bearer {access_token}`
- 同じアクセストークンを全APIで使える。
- 有効期限・リフレッシュ手順は特許庁の「アクセス方法.pdf」で確認し、`auth.py` に反映すること。
- 実装要件：
  - トークンはメモリ上にキャッシュし、期限切れの前に更新する。
  - APIステータスコード `210`（無効なトークン）を受けたら、refresh → 失敗したら再ログインして **1回だけ** リトライする。
  - `212`（無効な認証情報）は設定ミスとしてエラーを返す。リトライしない。
  - トークンの取得や更新が並行して走らないよう、`asyncio.Lock` で排他する。

### 3.3 レスポンス共通構造（JSON）

```json
{
  "result": {
    "statusCode": "100",
    "errorMessage": "",
    "remainAccessCount": "799",
    "data": { "...": "APIごとの詳細データ" }
  }
}
```

| キー | 型 | 内容 |
|---|---|---|
| `result` | object | レスポンス情報 |
| `statusCode` | string | APIステータスコード |
| `errorMessage` | string | エラー時のみ |
| `remainAccessCount` | string | その日の残りアクセス可能回数（**空の場合あり**） |
| `data` | object | 詳細データ（API別） |

### 3.4 APIステータスコード（`errors.py` に定義）

出典：https://ip-data.jpo.go.jp/pages/api_status.html

| statusCode | メッセージ | 区分 |
|---|---|---|
| 100 | （なし） | 正常 |
| 107 | 該当するデータがありません。 | データなし |
| 108 | 該当する書類実体がありません。 | データなし |
| 111 | 提供対象外の案件番号のため取得できませんでした。（平成・令和以外） | 対象外 |
| 203 | 1日のアクセス上限を超過したため閲覧を制限します。 | 上限超過 |
| 204 | パラメーターの入力された値に問題があります。 | 入力エラー |
| 208 | 「タブ文字、,、:、\|」の文字は利用できません。 | 入力エラー |
| 210 | 無効なトークンです。 | 認証 |
| 212 | 無効な認証情報です。 | 認証 |
| 301 | 指定された特許情報取得APIのURLは存在しません。 | URL誤り |
| 302 | 処理が時間内に終了しないため、タイムアウトになりました。 | 一時障害 |
| 303 | アクセスが集中しています。 | 一時障害 |
| 400 | 無効なリクエストです。 | 入力エラー |
| 999 | 想定外のエラーが発生しました。 | サーバー障害 |

### 3.5 コード表（`codes.py` に定義）

出典：https://ip-data.jpo.go.jp/pages/api_code_definition.html

- **番号種別**：01 出願番号（西暦4桁＋通番6桁）、02 公開番号、03 公表番号、04 再公表番号、05 公告番号、06 登録番号、07 審判番号、08 出訴事件番号、09 優先権主張国・番号、10 国際出願番号、11 国際公開番号、12 国際登録番号、90 庁内整理番号
- **書類実体有無**：0 無し／1 有り
- **書類識別**：空白 なし、S 書誌、L 請求の範囲、M 明細書、H 配列表、Z 図面、Y 要約書、T 添付書類、G 原データ、K 起案書、C 庁内書類、N 非構造化書類
- **IB書類フラグ**：0 DO出願以外／1 DO出願
- **出願人・代理人識別**：1 出願人／2 代理人
- 公開番号・公表番号・国際出願番号などの詳細な書式は「出願マスタ（特実）コード表」（特許情報標準データ仕様書）の 01340／01170／01250／01240 を参照すること。
- レスポンス中のコード値は、可能な範囲で「コード＋名称」に変換した補助フィールドを付けて返す（元の値は残す）。

### 3.5.1 HTTPステータスと API ステータスコードの対応（Swagger 定義より）

| HTTP | 返り得る statusCode | 内容 |
|---|---|---|
| 200 | 100, 107, 203, 208, 999 | 正常、該当データなし、**アクセス上限超過**、入力不可文字、想定外エラー |
| 401 | 210 | トークン無効 |
| 429 | 303 | アクセス集中 |
| 500 | 999 | 想定外エラー |
| 504 | 302, 999 | タイムアウト、想定外エラー |

- エラー時も JSON（`statusCode`／`errorMessage`／`remainAccessCount`／空の `data`）が返る。**HTTP 200 以外でもボディを読み、残回数を取り出すこと。**
- 正常終了以外の場合、`data` は空オブジェクトになる。

### 3.6 アクセス上限（2026-03-02 更新、1日あたり）

出典：`docs/20260302_API一覧.pdf`（2026年3月2日に全APIの上限が一律2倍に変更済み）

| No | API | 上限/日 | 形式 | Phase |
|---|---|---|---|---|
| 1-1 | 特許経過情報 `app_progress` | 800 | JSON | **1** |
| 1-2 | シンプル版特許経過情報 | 800 | JSON | 2 |
| 1-3 | 特許分割出願情報 | 60 | JSON | 2 |
| 1-4 | 特許優先基礎出願情報 | 60 | JSON | 2 |
| 1-5 | 特許申請人氏名・名称 | 400 | JSON | 2 |
| 1-6 | 特許申請人コード | 400 | JSON | 2 |
| 1-7 | 特許番号参照 | 100 | JSON | 2 |
| 1-8 | 特許申請書類 | 200 | XML（Zip内） | 3 |
| 1-9 | 特許発送書類 | 200 | XML（Zip内） | 3 |
| 1-10 | 特許拒絶理由通知書 | 200 | XML（Zip内） | 対象外 |
| 1-11 | 特許引用文献情報 | 100 | JSON | 2 |
| 1-12 | 特許登録情報 | 400 | JSON | 2 |
| 1-13 | 特許J-PlatPat固定アドレス取得 | 400 | JSON | 2 |
| 1-14 | 特許PCT出願の日本国内移行後の出願番号取得 | 400 | JSON | 2 |

（Phase の割り当ては暫定。実際の着手順はユーザーが指定する）

#### 各APIのパスとパラメータ（Swagger 定義より。Phase 2 以降で使用）

| パス（`/patent/v1/` 以下） | パラメータ |
|---|---|
| `app_progress/{出願番号}` | 出願番号 `^[0-9]{10}$`（西暦4桁＋0埋め6桁） |
| `app_progress_simple/{出願番号}` | 同上 |
| `divisional_app_info/{出願番号}` | 同上 |
| `priority_right_app_info/{出願番号}` | 同上 |
| `applicant_attorney_cd/{申請人コード}` | 申請人コード `^[0-9]{9}$`（コード表01520） |
| `applicant_attorney/{申請人氏名・名称}` | 完全一致 |
| `case_number_reference/{種別}/{案件番号}` | 種別 `application`／`publication`／`registration`。出願番号・公開/公表番号は10桁（西暦4桁＋0埋め）、登録番号は7桁（コード表01680） |
| `app_doc_cont_opinion_amendment/{出願番号}` | 出願番号（Zip内XML） |
| `app_doc_cont_refusal_reason_decision/{出願番号}` | 出願番号（Zip内XML） |
| `app_doc_cont_refusal_reason/{出願番号}` | 出願番号（Zip内XML）。**対象外**（`docs/DECISIONS.md` 19章） |
| `cite_doc_info/{出願番号}` | 出願番号 |
| `registration_info/{出願番号}` | 出願番号 |
| `jpp_fixed_address/{出願番号}` | 出願番号 |
| `pct_national_phase_application_number/{種別}/{案件番号}` | 種別 `international_application`／`international_publication`。国際出願番号＝国コード2文字＋10桁（西暦4桁＋0埋め）、国際公開番号＝`WO`＋10桁（西暦4桁＋0埋め） |

### 3.7 app_progress（特許経過情報取得API）の定義

- `GET /patent/v1/app_progress/{出願番号}`、出願番号は `^[0-9]{10}$`（例：`2020008423`）
- 返り得る statusCode：100 正常／107 該当データなし（出願番号に紐づく書誌情報がない）／203 アクセス上限超過／208 入力不可文字／210 トークン無効／302 タイムアウト／303 アクセス集中／999 想定外エラー
- 値がない項目は空文字、繰り返し項目で値がない場合は空配列になる。
- 日付は `YYYYMMDD` の文字列。

**`result.data` の項目**

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号 |
| `inventionTitle` | 発明の名称 |
| `applicantAttorney[]` | 申請人（出願人・代理人）：`applicantAttorneyCd` 申請人コード、`repeatNumber` 繰返番号、`name` 氏名・名称、`applicantAttorneyClass` 出願人・代理人識別（1 出願人／2 代理人） |
| `filingDate` | 出願日 |
| `publicationNumber` / `ADPublicationNumber` | 公開番号／公開番号（西暦変換） |
| `nationalPublicationNumber` / `ADNationalPublicationNumber` | 公表番号／公表番号（西暦変換） |
| `publicationDate` | 公開日 |
| `registrationNumber` / `registrationDate` | 登録番号／登録日 |
| `internationalApplicationNumber` | 国際出願番号 |
| `internationalPublicationNumber` / `internationalPublicationDate` | 国際公開番号／国際公開日 |
| `erasureIdentifier` | 抹消識別 |
| `expireDate` | 存続期間満了年月日 |
| `disappearanceDate` | 本権利消滅日 |
| `priorityRightInformation[]` | 優先権基礎情報：`parisPriorityApplicationNumber`／`parisPriorityDate`／`parisPriorityCountryCd`（パリ優先の出願番号・主張日・国コード）、`nationalPriorityLawCd` 国内優先権四法コード、`nationalPriorityApplicationNumber`、`nationalPriorityInternationalApplicationNumber`、`nationalPriorityDate` |
| `parentApplicationInformation` | 原出願情報：`parentApplicationNumber` 原出願番号、`filingDate` 出願日 |
| `divisionalApplicationInformation[]` | 分割出願群情報：`applicationNumber`、`publicationNumber`、`ADPublicationNumber`、`nationalPublicationNumber`、`ADNationalPublicationNumber`、`registrationNumber`、`internationalApplicationNumber`、`internationalPublicationNumber`、`erasureIdentifier`、`expireDate`、`disappearanceDate`、`divisionalGeneration`（分割出願の世代） |
| `bibliographyInformation[]` | 書類一覧（書誌）：`numberType` 番号種別（コード表）、`number` 番号、`documentList[]` |
| `bibliographyInformation[].documentList[]` | `legalDate` 受付日・発送日・作成日、`irirFlg` IB書類フラグ、`availabilityFlag` 書類実体有無、`documentCode` 中間書類コード、`documentDescription` 書類名、`documentNumber` 書類番号、`versionNumber` バージョン番号、`documentSeparator` 書類識別、`numberOfPages` ページ数、`sizeOfDocument` ドキュメントサイズ |

`documentList` の例（Swagger のサンプルより）：`{"legalDate":"20200310","documentCode":"A01","documentDescription":"特許査定","documentSeparator":"K", ...}`

**MCPツールの返却で行う加工**（元の値は必ず残す）
- 日付 `YYYYMMDD` に `*_iso`（`YYYY-MM-DD`）を併記する。
- `applicantAttorneyClass`、`numberType`、`irirFlg`、`availabilityFlag`、`documentSeparator`、
  `documentCode`、`erasureIdentifier`、`nationalPriorityLawCd`（`priorityRightInformation[]`内）に
  `*_name`（コード名称）を併記する。
- `documentList` は `legalDate` の昇順で並べ、経過の時系列として読みやすくする。
- 要約フィールド `summary` を付ける：発明の名称、出願人、出願日、公開番号、登録番号・登録日、最新の書類名とその日付、権利の状態（`erasureIdentifier`／`disappearanceDate`／`expireDate` から判断できる範囲で）。
- `erasureIdentifier`（コード表05310）・`nationalPriorityLawCd`（コード表01290）のコード値の
  意味は、ユーザー提供のマスタコード表PDFで入手・実装済み（2026-12-09、
  `docs/DECISIONS.md` 15章参照）。`codes.ERASURE_IDENTIFIER`／`codes.NATIONAL_PRIORITY_LAW_CD`。
- `documentCode`（中間書類コード。コード表C0840／C0860、約1,455件）も同じくユーザー提供の
  マスタコード表PDFから入手・実装済み（2026-12-09、`docs/DECISIONS.md` 16章参照）。
  件数が多いため`codes.py`の辞書ではなく`document_codes.py`（SQLite参照、
  `data/document_codes.sqlite`）で保持する。

---

### 3.8 app_progress_simple（シンプル版特許経過情報取得API）の定義

Phase 2 の最初に実装するAPI。定義は2026-12-09に、ブラウザでSwagger UI
（`https://ip-data.jpo.go.jp/api_guide/api_reference.html`）を開き、
`window.ui.specSelectors.specJson().toJS()` で抽出して確認した（`docs/openapi/app_progress_simple_response_schema.json`
に生データを保存）。

- `GET /patent/v1/app_progress_simple/{出願番号}`、出願番号は `^[0-9]{10}$`（例：`2020008423`）。app_progressと同じ。
- 返り得るHTTPステータス／statusCodeの組み合わせはapp_progressと同一：
  HTTP 200→`100`/`107`/`203`/`208`/`999`、401→`210`、429→`303`、500→`999`、504→`302`/`999`（3.5.1節の対応表がそのまま当てはまる）。
- `result`の構造（`statusCode`/`errorMessage`/`remainAccessCount`/`data`）もapp_progressと同一。

**`result.data` の項目**：app_progressの項目から次の3つを除いたもの。それ以外のキー
（`applicationNumber`、`inventionTitle`、`applicantAttorney[]`、`filingDate`、
`publicationNumber`系、`registrationNumber`/`registrationDate`、`internationalApplicationNumber`系、
`erasureIdentifier`、`expireDate`、`disappearanceDate`、`bibliographyInformation[]`
とその中の`documentList[]`）はapp_progressと同じ項目・意味。

- **含まれない**：`priorityRightInformation[]`（優先権基礎情報）
- **含まれない**：`parentApplicationInformation`（原出願情報）
- **含まれない**：`divisionalApplicationInformation[]`（分割出願群情報）

**MCPツールの返却で行う加工**：3.7と同じ方針（`*_iso`/`*_name`併記、`documentList`を
`legalDate`昇順に並べる、`summary`を付ける）。`summary`は優先権・原出願・分割出願の情報を
含まないため、その3項目を参照しない。

**Swaggerスキーマの記述についての注記（解決済み。docs/DECISIONS.md 6章参照）**：
このAPIのSwaggerスキーマでは`documentSeparator`のpatternが`^[0-9]{1}$`（数字1桁）、
`documentCode`のpatternが`^[0-9]{7}$`（数字7桁）と定義されているが、これは誤り。
2026-12-09の実API疎通確認（出願番号`JP2016182538`）で、`documentSeparator`は
app_progressと同じ英字（`S`/`Z`/`M`/`L`/`Y`/`K`/`C`等）、`documentCode`も同じ英数字混在
（`A63`/`A131`等）であることを確認した。実装は**app_progressと同じコード表
（`codes.py`のDOCUMENT_SEPARATOR）をそのまま適用する**。

---

### 3.9 divisional_app_info（特許分割出願情報取得API）の定義

Swagger定義は2026-12-09に、3.8節と同じ方法（Chromeブラウザで`window.ui.specSelectors.specJson().toJS()`
を実行）で抽出した（`docs/openapi/divisional_app_info_response_schema.json`に生データを保存）。

- `GET /patent/v1/divisional_app_info/{出願番号}`、出願番号は `^[0-9]{10}$`（例：`2007035937`）。app_progressと同じ。
- 返り得るHTTPステータス／statusCodeの組み合わせはapp_progressと同一：
  HTTP 200→`100`/`107`/`203`/`208`/`999`、401→`210`、429→`303`、500→`999`、504→`302`/`999`。
- `result`の構造（`statusCode`/`errorMessage`/`remainAccessCount`/`data`）も同一。
- **1日のアクセス上限は60回**（app_progress/app_progress_simpleの800回より少ない。3.6節の表参照）。

**`result.data` の項目**（app_progress／app_progress_simpleとは異なり、発明の名称・
出願人・書類一覧等は含まない。分割出願群の情報のみに特化したAPI）：

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号 |
| `parentApplicationInformation` | 原出願情報：`parentApplicationNumber` 原出願番号、`filingDate` 出願日 |
| `divisionalApplicationInformation[]` | 分割出願群情報：`applicationNumber`、`publicationNumber`、`ADPublicationNumber`、`nationalPublicationNumber`、`ADNationalPublicationNumber`、`registrationNumber`、`internationalApplicationNumber`、`internationalPublicationNumber`、`erasureIdentifier`、`expireDate`、`disappearanceDate`、`divisionalGeneration`（分割出願の世代） |

`parentApplicationInformation`と`divisionalApplicationInformation[]`はapp_progressの同名項目と
全く同じ構造（`codes.py`の共有モデルを再利用する）。

**MCPツールの返却で行う加工**：
- 日付（`parentApplicationInformation.filingDate`、`divisionalApplicationInformation[].expireDate`／
  `disappearanceDate`）に`*_iso`を併記する。
- app_progressの`summary`のような要約は付けない（発明の名称・書類一覧等の元情報が無く、
  要約する対象がないため）。
- `erasureIdentifier`のコード値の意味は、app_progressと同様に変換しない（未確定事項）。

---

### 3.10 priority_right_app_info（特許優先基礎出願情報取得API）の定義

Swagger定義は2026-12-09に、3.8・3.9節と同じ方法で抽出した
（`docs/openapi/priority_right_app_info_response_schema.json`に生データを保存）。

- `GET /patent/v1/priority_right_app_info/{出願番号}`、出願番号は `^[0-9]{10}$`（例：`2020008423`）。app_progressと同じ。
- 返り得るHTTPステータス／statusCodeの組み合わせはapp_progressと同一：
  HTTP 200→`100`/`107`/`203`/`208`/`999`、401→`210`、429→`303`、500→`999`、504→`302`/`999`。
- `result`の構造も同一。**1日のアクセス上限は60回**（divisional_app_infoと同じ。3.6節参照）。

**`result.data` の項目**（divisional_app_infoと同様、発明の名称・出願人・書類一覧等は
含まない。優先権基礎情報のみに特化したAPI）：

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号 |
| `priorityRightInformation[]` | 優先権基礎情報：`parisPriorityApplicationNumber`／`parisPriorityDate`／`parisPriorityCountryCd`（パリ優先の出願番号・主張日・国コード）、`nationalPriorityLawCd` 国内優先権四法コード、`nationalPriorityApplicationNumber`、`nationalPriorityInternationalApplicationNumber`、`nationalPriorityDate` |

`priorityRightInformation[]`はapp_progressの同名項目と全く同じ構造
（`_common.py`の共有モデルを再利用する）。

**MCPツールの返却で行う加工**：
- `parisPriorityDate`／`nationalPriorityDate`に`*_iso`を併記する。
- divisional_app_infoと同様、`summary`は付けない。
- `nationalPriorityLawCd`のコード値の意味は、app_progressと同様に変換しない（未確定事項）。

---

### 3.11 case_number_reference（特許番号参照API）の定義

Swagger定義は2026-12-09に、3.8〜3.10節と同じ方法で抽出した
（`docs/openapi/case_number_reference_response_schema.json`に生データを保存）。

これまでのAPI（出願番号1件を引数に取る）とは異なり、**「種別」と「案件番号」の
2つのパスパラメータ**を取る。出願番号・公開/公表番号・登録番号のいずれか1つを指定すると、
同じ案件の他の番号種別（出願番号／公開番号／公表番号／登録番号／国際公開番号）を
相互参照できる「番号の変換・参照」API。

- `GET /patent/v1/case_number_reference/{種別}/{案件番号}`
  - `種別`：`application`（出願番号）／`publication`（公開・公表番号）／`registration`（登録番号）のいずれか
  - `案件番号`：種別に応じた形式
    - `application`：出願番号10桁（西暦4桁＋0埋め6桁）
    - `publication`：公開番号・公表番号10桁（西暦4桁＋0埋め6桁）
    - `registration`：登録番号7桁（コード表01680）
- 返り得るstatusCode：100 正常／107 該当データなし／**111 提供対象外**（公開・公表番号が
  平成・令和以外の場合）／203 アクセス上限超過／204 パラメーター不正／208 入力不可文字／
  210 トークン無効／302 タイムアウト／303 アクセス集中／999 想定外エラー。
  HTTPステータスとの対応は3.5.1節の表と同一（200/401/429/500/504）。
- **1日のアクセス上限は100回**（3.6節参照）。

**`result.data` の項目**（他の番号種別との相互参照。配列ではなく単一オブジェクト）：

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号 |
| `publicationNumber` | 公開番号（西暦変換済み10桁） |
| `nationalPublicationNumber` | 公表番号（西暦変換済み10桁） |
| `registrationNumber` | 登録番号 |
| `internationalPublicationNumber` | 国際公開番号 |

**実装上の注意**：
- 出願番号1件のみを引数に取る他のAPI（app_progress等）とURL形状が異なるため、
  `apis/_common.py`の`fetch_progress`（出願番号専用）は使わず、`apis/case_number_reference.py`
  に専用の取得フロー（正規化→キャッシュ→上限チェック→API呼び出し）を実装する。
  キャッシュキーは`種別:正規化後の番号`とする（同じ番号文字列でも種別が異なれば別案件の
  可能性があるため）。
- `種別`に応じた番号正規化は、`numbers.py`の`normalize_application_number`
  （`application`）／`normalize_publication_number`（`publication`）／
  `normalize_registration_number`（`registration`）を使う。これに合わせて、
  `normalize_patent_number`MCPツールのkindにも`"registration"`を追加した
  （7.2節のdocstringも更新）。
- **MCPツールの返却で行う加工**：日付項目が無いため`*_iso`併記は不要。`summary`も付けない。

---

### 3.12 cite_doc_info（特許引用文献情報取得API）の定義

Swagger定義は2026-12-09に、3.8〜3.11節と同じ方法で抽出した
（`docs/openapi/cite_doc_info_response_schema.json`に生データを保存）。

- `GET /patent/v1/cite_doc_info/{出願番号}`、出願番号は `^[0-9]{10}$`（例：`2020008423`）。app_progressと同じ。
- 返り得るHTTPステータス／statusCodeの組み合わせはapp_progressと同一（111は無い）：
  HTTP 200→`100`/`107`/`203`/`208`/`999`、401→`210`、429→`303`、500→`999`、504→`302`/`999`。
- **1日のアクセス上限は100回**（3.6節参照）。

**`result.data` の項目**：

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号 |
| `patentDoc[]` | 特許文献情報（引用された特許文献）：`draftDate` 起案日、`citationType` 種別（コード表07010）、`citationOrder` 引用順番、`documentNumber` 文献番号（コード表07020） |
| `nonPatentDoc[]` | 非特許文献情報（引用された非特許文献）：`draftDate` 起案日、`citationType` 種別（コード表07010）、`citationOrder` 引用順番、`documentType` 文献分類（コード表07060）、`authorName` 著者/翻訳者名、`paperTitle` 論文名/タイトル、`publicationName` 刊行物名、`issueCountryCd` 発行国コード（コード表07070）、`publisher` 発行所／発行者、`issueDate` 発行／受入年月日、`issueDateType` 年月日フラグ（コード表07080）、`issueNumber` 版数／巻／号数、`citationPages` 引用頁 |

**Swaggerスキーマの記述についての注記（解決済み。docs/DECISIONS.md 8章参照）**：
`patentDoc`／`nonPatentDoc`はSwaggerスキーマ上は単一オブジェクト（配列ではない）として
定義されていたが、これは誤り。2026-12-09の実API疎通確認（出願番号`JP2016182538`）で、
実際には**配列**で返ってくることを確認した（他のAPIと同様の繰り返し項目として扱う）。

**コード表の入手・実装（2026-12-09。docs/DECISIONS.md 14章参照）**：`citationType`
（コード表07010）、`documentType`（コード表07060）、`issueCountryCd`（コード表07070）、
`issueDateType`（コード表07080）は、`docs/引用文献マスタコード表.pdf`を基に
`codes.py`（`CITATION_TYPE`／`CITE_DOC_CLASSIFICATION`／`ISSUE_COUNTRY_CD`／
`ISSUE_DATE_TYPE`）へコード表を実装し、`*_name`を併記するようにした。`citationType`は
実データ（出願番号JP2016182538）、`documentType`／`issueCountryCd`／`issueDateType`は
非特許文献を含む実データ（出願番号JP2025090552）で、いずれも値が一致することを
確認済み。コード表に無い値はこれまで通り変換しない。

**MCPツールの返却で行う加工**：
- `patentDoc.draftDate`／`nonPatentDoc.draftDate`／`nonPatentDoc.issueDate`に`*_iso`を併記する。
- `patentDoc.citationType`／`nonPatentDoc.citationType`／`nonPatentDoc.documentType`／
  `nonPatentDoc.issueCountryCd`／`nonPatentDoc.issueDateType`に`*_name`を併記する
  （コード表に無い値は付けない）。
- divisional_app_info等と同様、`summary`は付けない。

---

### 3.13 jpp_fixed_address（特許J-PlatPat固定アドレス取得API）の定義

Swagger定義は2026-12-09に、3.8〜3.12節と同じ方法で抽出した
（`docs/openapi/jpp_fixed_address_response_schema.json`に生データを保存）。

これまでのAPIの中で最も単純な構造で、出願番号から J-PlatPat（特許情報プラットフォーム）
上の該当案件ページの固定URLを1つ返すだけ。日付・コード値を含まない。

- `GET /patent/v1/jpp_fixed_address/{出願番号}`、出願番号は `^[0-9]{10}$`。app_progressと同じ。
- 返り得るHTTPステータス／statusCodeの組み合わせはapp_progressと同一（111は無い）：
  HTTP 200→`100`/`107`/`203`/`208`/`999`、401→`210`、429→`303`、500→`999`、504→`302`/`999`。
- **1日のアクセス上限は400回**（3.6節参照）。

**`result.data` の項目**：

| キー | 内容 |
|---|---|
| `URL` | J-PlatPat固定アドレス |

**MCPツールの返却で行う加工**：日付・コード値が無いため、加工は不要（元の値をそのまま返す）。
`summary`も付けない。

---

### 3.14 pct_national_phase_application_number（特許PCT出願の日本国内移行後の出願番号取得API）の定義

Swagger定義は2026-12-09に、3.8〜3.13節と同じ方法で抽出した
（`docs/openapi/pct_national_phase_application_number_response_schema.json`に生データを保存）。

case_number_referenceと同様、**「種別」と「案件番号」の2つのパスパラメータ**を取る。
国際出願番号または国際公開番号を指定すると、PCT出願が日本国内移行した後の
（国内の）出願番号を取得できる。

- `GET /patent/v1/pct_national_phase_application_number/{種別}/{案件番号}`
  - `種別`：`international_application`（国際出願番号）／`international_publication`（国際公開番号）のいずれか
  - `案件番号`：種別に応じた形式
    - `international_application`：国コード2文字＋西暦4桁＋0埋め6桁（例：`JP2019011858`）
    - `international_publication`：`WO`＋西暦4桁＋0埋め6桁
- 返り得るstatusCode：100 正常／107 該当データなし／203 アクセス上限超過／204 パラメーター不正／
  208 入力不可文字／210 トークン無効／302 タイムアウト／303 アクセス集中／999 想定外エラー
  （111は無い）。HTTPステータスとの対応は3.5.1節の表と同一（200/401/429/500/504）。
- **1日のアクセス上限は400回**（3.6節参照）。

**`result.data` の項目**（単一フィールドのみ）：

| キー | 内容 |
|---|---|
| `applicationNumber` | 出願番号（日本国内移行後、10桁） |

**実装上の注意**：
- case_number_referenceと同じ理由（URL形状が種別＋案件番号の2パラメータ）で、
  `apis/_common.py`の`fetch_progress`は使わず、`apis/pct_national_phase_application_number.py`
  に専用の取得フローを実装する。キャッシュキーは`種別:正規化後の番号`とする。
- `種別`に応じた番号正規化は、`numbers.py`の`normalize_international_application_number`
  （`international_application`）／`normalize_international_publication_number`
  （`international_publication`）を使う（いずれもPhase 1の4.4節で関数のみ実装済み。
  このAPIが初めての実使用先になる）。
- **MCPツールの返却で行う加工**：単一フィールドのみで日付・コード値が無いため不要。
  `summary`も付けない。

---

### 3.15 app_doc_cont_opinion_amendment（特許申請書類取得API）の定義

Swagger定義は2026-12-25に抽出した（`docs/openapi/app_doc_cont_opinion_amendment_definition.json`）。
XMLの仕様書とDTDは `docs/xml_spec/`（意見書＝`pat-rspn.dtd`、手続補正書＝`pat-amnd.dtd`）。

- `GET /patent/v1/app_doc_cont_opinion_amendment/{出願番号}`、出願番号は `^[0-9]{10}$`。
- **1日のアクセス上限は200回**（3.6節参照）。
- 返り得るstatusCodeはapp_progressの組み合わせに **108（該当書類実体なし）** を加えたもの。

**成功時の応答は2通りある**：

| 条件 | 応答 |
|---|---|
| 書類の合計が10MB以下 | Zip（`application/zip`）。**残回数（`remainAccessCount`）は含まれない** |
| 書類の合計が10MB超 | JSON（statusCode 100）。`data.URL` にZipの一時ダウンロードURL（Amazon S3の署名付きURL） |

- 応答がZipかどうかは `Content-Type` ではなく先頭バイトで判定する。
- `data.URL` から取得するときは**特許庁のアクセストークンを送らない**。接続先は `https` かつ
  `*.amazonaws.com`／`*.jpo.go.jp` に限る。

**Zipの構成**：`{中間コード}_{書類番号}/JPOXMLDOC01-jpbibl.xml`（例：`A53_50800695453/…`）。
文字コードはShift_JIS。フォルダ名を書類ID（`document_id`）として使う。

**本文の加工**：
- 請求項・段落・明細書の区分には `【請求項1】`・`【0001】`・`【技術分野】` 等の見出しを付ける。
- 下線 `<u>`（補正箇所を示す）と `<sup>`／`<sub>` はタグのまま残す。
- 画像は `［画像: ファイル名］` で位置だけを示す。
- 補正方法は `1` 追加／`2` 削除／`3` 変更。補正対象の書類名は `jp:contents-of-amendment` の
  `jp:kind-of-document` 属性から決める。
- 住所・電話番号・ファクシミリ番号・連絡先・納付番号は返さない。

**保存**：原本Zipを `{FILES_DIR}/{API名}/{出願番号}.zip` に保存し、キャッシュ期間内は再利用する。
解析結果は保存せず、毎回作り直す。

### 3.16 app_doc_cont_refusal_reason_decision（特許発送書類取得API）の定義

Swagger定義は2026-12-25に抽出した（`docs/openapi/app_doc_cont_refusal_reason_decision_definition.json`）。
XMLの仕様書とDTDは `docs/xml_spec/`（Ver1.0＝`ntc-pt-e.dtd`、Ver1.1＝`ntc-pt-e-rn.dtd`）。

- `GET /patent/v1/app_doc_cont_refusal_reason_decision/{出願番号}`、出願番号は `^[0-9]{10}$`。
- **1日のアクセス上限は200回**（3.6節参照）。
- 対象は拒絶理由通知書（`A131`）・特許査定（`A01`）・拒絶査定（`A02`）・補正の却下の決定（`A191`）。
- 応答の判定、書類が無い場合（107／108）、保存の扱いは3.15節と同じ。
- 1-8にある「合計10MB超はダウンロードURLを返す」という記載は、このAPIの定義には無い。返された場合は
  3.15節と同じ処理で取得する。

**Zipの構成**：直下に `{書類番号}-jpntce.xml` が並ぶ（Swagger定義の図にある外側のフォルダは無い）。
文字コードはShift_JIS。ファイル名の書類番号を書類ID（`document_id`。例 `06108061091`）として使う。

**XMLの版**：2021年5月6日以降の一部と2021年7月26日以降の全部がVer1.1で、タグ名の末尾に `-rn` が
付く（例 `jp:notice-pat-exam-rn`）。起案日では区別できないため、`-rn` を除いて両方を同じ処理で読む。

**一覧の項目**：書類コードは書類要素のタグ名（`…-a131` 等）、書類名は `jp:document-name` から取る。
起案日（`draftingDate`）は発送日ではない。発送日はこのXMLに含まれない。

**本文の加工**：3.15節と同じ。加えて次のとおり。
- 結論・本文・教示文を返し、決裁欄（部長・審査長等の氏名）は返さない。
- 特許査定は、査定固有部と参考情報（FI、調査分野、参考特許文献等）を見出し付きで本文の後に付ける。

### 3.17 registration_info（特許登録情報取得API）の定義

Swagger定義は2026-12-25に抽出した（`docs/openapi/registration_info_response_schema.json`）。

- `GET /patent/v1/registration_info/{出願番号}`、出願番号は `^[0-9]{10}$`。
- 返り得るstatusCodeはapp_progressと同じ（111は無い）。
- **1日のアクセス上限は400回**（3.6節参照）。

**`result.data` の項目**：

| キー | 内容 |
|---|---|
| `applicationNumber`、`filingDate` | 出願番号、出願日 |
| `registrationNumber`、`registrationDate` | 登録番号、登録日 |
| `decisionDate`、`appealTrialDecisiondDate` | 査定日、審決日（綴りはAPIの定義どおり） |
| `rightPersonInformation[]` | 権利者情報：`rightPersonCd` 権利者コード、`rightPersonName` 権利者名 |
| `inventionTitle`、`numberOfClaims` | 発明の名称、請求項の数 |
| `expireDate` | 存続期間満了年月日 |
| `nextPensionPaymentDate`、`lastPaymentYearly` | 次期年金納付期限、最終納付年分 |
| `erasureIdentifier`、`disappearanceDate` | 本権利抹消識別（コード表05310）、本権利抹消日 |
| `updateDate` | 更新日付 |

**MCPツールの返却で行う加工**：
- 日付に `*_iso`、`erasureIdentifier` に `*_name` を併記する。
- `summary.rightsStatus` に権利の状態を要約する（app_progressと同じ判定。`docs/DECISIONS.md` 10章）。

Swaggerの応答例ではキーが `nextPensionPaymentDate'` と引用符付きだが、誤記である。実際の応答は
定義どおり `nextPensionPaymentDate`（実APIで確認済み。`docs/DECISIONS.md` 21章）。

### 3.18 applicant_attorney_cd（特許申請人氏名・名称取得API）の定義

Swagger定義は2026-12-25に抽出した（`docs/openapi/applicant_attorney_cd_response_schema.json`）。

- `GET /patent/v1/applicant_attorney_cd/{申請人コード}`、申請人コードは `^[0-9]{9}$`（例：`718000266`）。
- 返り得るstatusCodeはapp_progressと同じ（111は無い）。**1日のアクセス上限は400回**。
- `result.data` の項目は `applicantAttorneyName`（申請人氏名・名称）のみ。

### 3.19 applicant_attorney（特許申請人コード取得API）の定義

Swagger定義は2026-12-25に抽出した（`docs/openapi/applicant_attorney_response_schema.json`）。

- `GET /patent/v1/applicant_attorney/{申請人氏名・名称}`。**完全一致**で検索する。
- 返り得るstatusCodeはapp_progressと同じ（111は無い）。**1日のアクセス上限は400回**。
- `result.data` の項目は `applicantAttorney[]`（`applicantAttorneyCd` 申請人コード、`name` 氏名・名称）。
- 半角の英数字・記号・空白・カナは、全角に変換してから検索する（`docs/DECISIONS.md` 22章）。
  変換したときは `warnings` に検索した名称を示す。
- 名称はURLのパスに入るため、全ての文字をパーセント符号化する。

---

## 4. 番号の正規化・変換（`numbers.py`）

API呼び出しの前に必ず通す。**この処理はAPIを呼ばないので、アクセス回数を消費しない。**

### 4.1 共通の前処理

1. 全角英数字・全角記号を半角に変換（NFKC正規化）
2. 前後の空白を除去し、内部の空白は削除
3. 禁止文字（タブ、`,`、`:`、`|`）が含まれていたらエラー（API側コード208に相当）
4. ハイフンの揺れ（`‐`, `－`, `ー`, `―` など）を `-` に統一

### 4.2 出願番号 → 10桁（西暦4桁＋通番6桁）

| 入力例 | 出力 |
|---|---|
| `2020008423` | `2020008423` |
| `2020-008423` / `特願2020-008423` / `特願2020-8423` | `2020008423`（通番は6桁にゼロ埋め） |
| `特願平10-123456` / `平10-123456` / `特願H10-123456` | `1998123456` |
| `特願昭63-12345` / `S63-012345` | `1988012345` |
| `特願令2-xxxxx`（念のため対応） | `2020xxxxxx` |
| `JP2020-008423` / `JP2020008423` | `2020008423` |

- 和暦→西暦：**昭和 N → 1925+N、平成 N → 1988+N、令和 N → 2018+N**
- 元号の表記として、漢字（昭・平・令）、英字（S・H・R）、正式名（昭和・平成・令和）を受け付ける。
- 年の範囲チェック：昭和 1〜64、平成 1〜31、令和 1〜（現在年まで）。西暦は 1950〜現在年。
- 通番は1〜6桁の数字。7桁以上はエラー。
- **昭和の番号は変換するが、API側で 111（提供対象外）になる可能性が高いので、返却時に注意文を付ける。**
- 実用新案（`実願`）や意匠（`意願`）など、特許以外の接頭辞はエラーとして「特許出願番号ではありません」と返す。

### 4.3 公開番号（Phase 2 以降の番号参照APIで使用。関数は Phase 1 で作る）

| 入力例 | 出力 |
|---|---|
| `特開2005-123456` / `JP2005-123456A` | `2005123456` |
| `特開平10-123456` | `1998123456` |
| `特開昭63-012345` | `1988012345` |

- 末尾の種別記号（`A`, `A1` 等）は除去する。
- 公表番号（`特表2020-123456` → `2020123456`、`特表平10-123456` → `1998123456`）も同じく10桁にする（番号参照APIでは公開・公表番号とも10桁）。
- 再公表（`再表`）は番号種別04。変換関数は用意するが、どのAPIで使えるかは Phase 2 で確認する。
- 変換結果には番号種別コード（02/03/04）を付けて返す。

### 4.3.1 登録番号

- `特許第6036291号`／`特許6036291`／`JP6036291B2` → `6036291`（**7桁**。コード表01680。7桁未満は左ゼロ埋め）

### 4.4 国際出願番号・国際公開番号（1-14 で使用。Phase 1 では関数と単体テストまで）

Swagger 定義上の書式：
- **国際出願番号：国コード2文字＋10桁（西暦4桁＋0埋め6桁）**
- **国際公開番号：`WO`＋10桁（西暦4桁＋0埋め6桁）**

| 入力例 | 出力 |
|---|---|
| `PCT/JP2020/012345` | `JP2020012345` |
| `PCT/JP2020/12345` | `JP2020012345` |
| `PCT/JP20/12345`（2003年以前の旧形式。年2桁） | `JP2020012345`（年2桁は 50〜99→19xx、00〜49→20xx） |
| `PCT/US2019/054321` | `US2019054321` |
| `WO2020/123456` / `WO 2020/123456 A1` / `WO2020123456` | `WO2020123456` |
| `WO02/12345`（旧形式。年2桁） | `WO2002012345` |

- 旧形式は通番の桁数が異なる時期がある。ゼロ埋めで6桁に収まらない場合はエラーにする。
- 実際にこの書式で通るかは、1-14 実装時に疎通確認し、`DECISIONS.md` に記録する。

### 4.5 返却値

```python
@dataclass
class NormalizedNumber:
    original: str          # 入力そのまま
    normalized: str        # API投入用
    number_type: str       # 番号種別コード（01, 02, ...）
    era_converted: bool    # 和暦→西暦の変換をしたか
    warnings: list[str]    # 例：「昭和の番号は提供対象外の可能性があります」
```

---

## 5. エラー処理（`errors.py`）

### 5.1 判定順序

1. **入力バリデーションエラー**：API を呼ばずに即返す（回数を消費しない）。最終的に `^[0-9]{10}$` に一致しない場合もここで止める。
2. **HTTPステータスコードが 200 以外**：エラーとし、「特許庁APIでエラーが発生しました（HTTP {code}）」に 3.5.1 の対応表による説明を付けて返す。
   - ボディが JSON として読めれば `statusCode`／`errorMessage`／`remainAccessCount` も取り出して返す。
   - 401／429／500／504 以外のコードは汎用メッセージにする。
3. **HTTP 200 で `statusCode != "100"`**：3.4 の表のメッセージを返す。**203（アクセス上限超過）はここで検出される。**
   - 107／108 は「該当データなし」として、エラーではなく正常な結果として扱う（`ok: true, found: false`）。
4. **通信エラー**（タイムアウト・接続失敗）：「特許庁APIに接続できませんでした」と返す。

### 5.2 リトライ方針

| 状況 | リトライ |
|---|---|
| 210 無効トークン | トークンを更新して1回 |
| 302 タイムアウト／303 高負荷／HTTP 5xx／通信エラー | 指数バックオフで最大2回（1秒→3秒） |
| それ以外 | しない（回数の無駄遣いを避ける） |

**リトライもアクセス回数を消費する可能性がある**ので、回数を `quota.py` に記録すること。

### 5.3 メッセージ

- 利用者（Claude Desktop 経由の事務所員）向けに、**日本語で、次に何をすればよいかが分かる文言**にする。
  - 例：「1日のアクセス上限（800回）に達しました。明日0時（JST）以降に再度お試しください。」
- スタックトレースや内部情報はツールの結果に含めず、サーバーのログにだけ出す。

---

## 6. アクセス上限・残回数の管理（`quota.py`）

1. **API の残回数を必ず返す**：レスポンスの `remainAccessCount` を、ツールの結果の `quota.remaining` に入れる（空の場合は `null`）。
2. **サーバー側でも数える**：API ごとに、日次（JST 0時リセット）の呼び出し回数を SQLite（`/data/quota.db`、ボリュームで永続化）に記録する。
   - APIが返した残回数は、取得した当日（JST）の間だけ有効とする。残回数を含まない応答（Zip）では、保存済みの値を1減らす。
   - API ごとの上限値は 3.6 の表を `config` に持つ（`.env` で上書き可能にする。上限の変更や法人向け緩和に対応するため）。
3. **事前ブロック**：残回数（APIから返った最新値、なければ自前のカウント）が 0 の場合は API を呼ばずにエラーを返す。
4. **警告**：残回数が上限の10%を下回ったら、結果に `quota.warning` を付ける。
5. **キャッシュ（推奨）**：同じ出願番号の結果を SQLite に保存し、TTL（既定24時間、`.env` で変更可能）の間は API を呼ばずに返す。
   - キャッシュから返した場合は `source: "cache"` と取得日時を明記する。
   - ツールに `force_refresh: bool = False` 引数を用意する。
6. 上限は特許庁のアカウント単位で、**事務所全体で共有**される前提で設計する。

---

## 7. MCP ツール仕様（Phase 1）

**Phase 2での追加方針（J-PlatPat案内）**：出願番号を指定する系のツール
（`get_patent_progress`／`get_patent_progress_simple`／`get_divisional_app_info`／
`get_priority_right_app_info`／`get_cite_doc_info`／`get_case_number_reference`／
`get_pct_national_phase_application_number`）が正常に情報を取得した場合、各ツール
自身の返却値`message`の末尾に、出願番号から**ローカルで組み立てたJ-PlatPat固定URL**
を含む一文を付ける：

```
🔗 詳細はJ-PlatPatで確認できます：https://www.j-platpat.inpit.go.jp/c1801/PU/JP-{出願年}-{出願番号6桁}/10/ja
```

さらに、**トップレベルの`jplatpat_url`キー**（成功時はURL文字列、それ以外は`None`）を
全ツールの返却値に常に持たせる。`message`の自然文はLLMが読み飛ばす・要約で落とす
リスクがあるため（実際にユーザー環境で発生した）、構造化データとして確実に拾える
場所を用意する狙い。

（`apis/_common.py`の`build_jplatpat_url`／`jplatpat_hint`／`_build_success_payload`
（`fetch_progress`経由）／`build_reference_success_payload`（`case_number_reference`・
`pct_national_phase_application_number`の専用取得フロー用）。`fetch_progress`の
`suggest_jpp_fixed_address`引数は`message`内の案内文のみを制御し（`get_jpp_fixed_address`
自身には付けない）、`jplatpat_url`キー自体はsuggestの値に関わらず常に含める。
出願番号の形式に合わずURLを組み立てられない場合、`message`はフォールバックの定型文
（`JPP_FIXED_ADDRESS_HINT`）、`jplatpat_url`は`None`になる）。

**経緯**：当初はFastMCPサーバーの`instructions`に案内指示を記載したが反映されず、
次に各ツールの`message`に固定の案内文（「jplatpatを確認して、とお尋ねください」）を
付けて`get_jpp_fixed_address`の呼び出しを促す方式にした。その後、J-PlatPatの
「固定アドレス」機能が返すURLには出願番号から機械的に導出できる規則があることを
ブラウザで実機検証して確認した（`docs/DECISIONS.md`参照）ため、
`get_jpp_fixed_address`（特許庁APIを1回消費する）を呼ばずに**ローカルでURLを
組み立てる**方式に変更した。これはJPOの非公式なURL形状への依存であり仕様変更で
壊れる可能性があるため、`get_jpp_fixed_address`自体は撤去せず残し、ローカル生成が
失敗した場合や挙動確認が必要な場合のフォールバック手段として維持する。
その後、実運用で「`message`末尾にURLが入らないことがある」との報告があり、
2つの原因が判明した：(1) `case_number_reference`・`pct_national_phase_application_number`
が独自のキャッシュ機構を持ち、ロジック変更前にキャッシュされた古い`message`を
返し続けていた（`fetch_progress`側は既に生データキャッシュ方式に直してあったが、
この2APIには波及していなかった）、(2) `message`という自然文に情報を載せる方式は、
呼び出し側のLLMがそれを読み飛ばして要約してしまうリスクがある。(1)は
`case_number_reference`・`pct_national_phase_application_number`のキャッシュも
`fetch_progress`と同様の生データキャッシュ方式に直し、(2)はトップレベルの
`jplatpat_url`キーを新設することで対応した。
個々のツールのレスポンス形式（`message`フィールドの内容、`jplatpat_url`キーの追加）は
変わるが、`data`の構造は変更しない。

**Phase 2での追加方針（公開番号の自動変換）**：`fetch_progress`を使う出願番号指定系
ツール（`get_patent_progress`／`get_patent_progress_simple`／`get_divisional_app_info`／
`get_priority_right_app_info`／`get_cite_doc_info`／`get_jpp_fixed_address`）は、
引数`application_number`が出願番号として解釈できない場合、公開番号・公表番号・
再公表番号として解釈できないか試す。解釈できれば`case_number_reference`
（kind="publication"）を内部で呼んで出願番号に変換してから、本来のAPIを呼ぶ。

- 出願番号を直接渡した場合は従来通りAPIアクセス1回のまま。公開番号を渡した場合のみ、
  変換のための`case_number_reference`呼び出し（1回）が追加される（計2回。ただし結果は
  それぞれキャッシュされるため、同じ番号への再問い合わせでは消費しない）。
- 変換した場合は`warnings`に「公開番号として解釈し、出願番号◯◯に変換して照会しました。」
  を追加し、`input.original`にはユーザーが入力した公開番号の文字列をそのまま残す。
- `get_case_number_reference`・`get_pct_national_phase_application_number`は元々
  出願番号・公開番号・登録番号等を明示的な`kind`付きで受け取る設計のため、この自動変換の
  対象外（変更なし）。
- 実装：`apis/_common.py`の`_resolve_application_number`。循環import回避のため
  `case_number_reference.fetch_case_number_reference`を関数内で遅延importする。

### 7.1 `get_patent_progress`（特許経過情報取得）

```python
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
    特許査定など）は書類一覧から時系列で読み取れる。

    Args:
        application_number: 特許の出願番号。次のような表記を受け付け、自動で10桁
            （西暦4桁＋通番6桁）に変換する。
            「2020008423」「特願2020-008423」「特願平10-123456」「特願昭63-12345」
        force_refresh: True のとき、キャッシュを使わず API を呼び出す。

    Returns:
        ok, found, application_number（正規化前後）, data, quota（残回数）,
        source（api/cache）, warnings, message を含む dict。

    Notes:
        - 1日のアクセス上限：800回（事務所全体で共有）。
        - 平成・令和以外の番号は提供対象外（statusCode 111）。
    """
```

**※ docstring は 3.7 の項目定義をもとにしている。** これは Claude がツールを選ぶ判断材料になるので、実装後に過不足がないか確認すること。

### 7.2 `normalize_patent_number`（番号変換。API を呼ばない）

```python
@mcp.tool
def normalize_patent_number(number: str, kind: str = "auto") -> dict:
    """
    特許の出願番号・公開番号などを、特許庁API用の形式に変換する（API回数は消費しない）。
    和暦（昭和・平成・令和）は西暦に変換する。
    kind: "application" | "publication" | "international_application" |
          "international_publication" | "registration" | "auto"
    """
```

### 7.3 `get_api_quota_status`（残回数の確認。API を呼ばない）

API ごとの「上限／本日の使用数（自前カウント）／APIが最後に返した残回数とその時刻」を返す。

### 7.3.1 `get_application_documents`（特許申請書類。Phase 3）

```python
get_application_documents(application_number, document_id=None, offset=0, force_refresh=False)
```

- `document_id` なし：書類一覧（`data.documents[]`）を提出日順に返す。
- `document_id` あり：その書類の本文（`data.text`）を返す。1回に最大3万文字で、続きがあれば
  `data.next_offset` を返す。
- 一覧の取得後に本文を取得しても、キャッシュ期間内は特許庁APIのアクセス回数を消費しない。

### 7.3.2 `get_dispatched_documents`（特許発送書類。Phase 3）

```python
get_dispatched_documents(application_number, document_id=None, offset=0, force_refresh=False)
```

使い方と返却の形は7.3.1と同じ。一覧（`data.documents[]`）は起案日順に返す。

### 7.3.3 `get_registration_info`（特許登録情報。Phase 2）

```python
get_registration_info(application_number, force_refresh=False)
```

権利者、年金の納付状況、存続期間満了日等を返す。登録されていない出願では `found` が false になる。

### 7.3.4 `get_applicant_name`・`get_applicant_code`（申請人氏名・名称／申請人コード。Phase 2）

```python
get_applicant_name(applicant_code, force_refresh=False)
get_applicant_code(applicant_name, force_refresh=False)
```

特定の案件に結び付かないため、`jplatpat_url` は常に null とする。

### 7.4 返却形式（全ツール共通）

```json
{
  "ok": true,
  "found": true,
  "api": "app_progress",
  "input": {"original": "特願平10-123456", "normalized": "1998123456", "era_converted": true},
  "data": { "...": "API の data をそのまま。コード値には *_name の補助フィールドを付ける" },
  "quota": {"remaining": 799, "daily_limit": 800, "warning": null},
  "source": "api",
  "fetched_at": "2026-12-08T18:30:00+09:00",
  "warnings": [],
  "message": "取得しました。本日の残りアクセス回数：799回"
}
```

- エラー時は `ok: false`、`message` にエラー内容、`error: {http_status, api_status_code, kind}` を入れる。**エラー時でも `quota` は分かる範囲で返す。**
- 応答が非常に大きい場合に備え、`data` のサイズが閾値（例：200KB）を超えたら要約版にして、全文はキャッシュから取り出せるようにする（Phase 1 では閾値超過の警告を出すだけでよい）。

### 7.5 レスポンスのパーサ

- `client.py` では、JSON系APIは `get_json`、Zip系APIは `get_zip` で呼び出す。認証・リトライ・残回数の処理は共通化する。Zip内XMLの解析は `apis/_document_xml.py` で行う。

---

## 8. Phase 1 実装タスク（この順で進める）

1. [ ] プロジェクトの雛形を作る（uv, pyproject, ディレクトリ構成, `.env.example`, `.dockerignore`）
2. [ ] 3.7 の項目定義を Pydantic モデル（`apis/patent_progress.py`）にする。未知の項目が来ても落ちないように `extra="allow"` にする
3. [ ] `errors.py` に 3.4 と 3.5.1 の対応表を実装する
4. [ ] `numbers.py` と単体テスト（4章の表をすべてテストケースにする。異常系も含める）
5. [ ] `errors.py` ／ `codes.py`
6. [ ] `auth.py`（トークンの取得・更新・排他制御）
7. [ ] `quota.py`（SQLite、JST 日次リセット、キャッシュ）
8. [ ] `client.py`（共通呼び出し、リトライ、残回数の反映）
9. [ ] `apis/patent_progress.py` と `server.py`（3つのツール）
10. [ ] テスト：httpx の通信をモック（respx）して、正常（3.7 の Swagger サンプルを元にしたフィクスチャ）、HTTP 200＋107、**HTTP 200＋203**、HTTP 401＋210→再取得、HTTP 429＋303、HTTP 500＋999、HTTP 504＋302、通信エラーを確認
11. [ ] Dockerfile と docker-compose.yml、起動手順を README に書く
12. [ ] 実際の API で1件だけ疎通確認（**ユーザーの了承を得てから**。回数を消費するため）
13. [ ] Claude Desktop からの接続手順を README に書く

---

## 9. 設定・デプロイ

### 9.1 `.env.example`（キーの値は書かない）

```
# 特許庁API
JPO_API_BASE_URL=https://ip-data.jpo.go.jp/api/patent/v1
JPO_TOKEN_URL=
JPO_USERNAME=
JPO_PASSWORD=

# MCPサーバー
MCP_HOST=0.0.0.0
MCP_PORT=8000
MCP_AUTH_TOKENS=          # LAN内クライアント用。カンマ区切りで利用者ごとに発行
LOG_LEVEL=INFO

# 上限・キャッシュ
QUOTA_DB_PATH=/data/quota.db
FILES_DIR=/data/files
CACHE_TTL_HOURS=24
QUOTA_WARN_RATIO=0.1
# 上限の上書き（例）
# QUOTA_LIMIT_APP_PROGRESS=800
```

### 9.2 Docker

- ベースイメージ：`python:3.12-slim`。root 以外のユーザーで実行する。
- `.env` は `env_file` で渡す。**`ENV` や `ARG` で秘密情報を渡さない。** `.dockerignore` に `.env` を入れる。
- `/data` を名前付きボリュームにする（残回数・キャッシュを永続化）。
- `restart: unless-stopped`、healthcheck を設定する。
- ポートは LAN 内のみに公開する（接続元を制限する必要があることを README に書く）。

### 9.3 LAN内クライアントの認証

- MCP サーバーの入口で Bearer トークンを検証する（FastMCP の認証機能、またはミドルウェアで）。
- 利用者ごとにトークンを発行し、ログに利用者IDを残す（誰がどの出願番号を照会したか）。
- HTTPS 化（Caddy のリバースプロキシなど）は Phase 2 で検討する。Phase 1 は LAN 内の HTTP でよい。

### 9.4 Claude Desktop の設定例（README に記載）

```json
{
  "mcpServers": {
    "jpo-patent": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://<server-ip>:8000/mcp",
               "--header", "Authorization:${AUTH_HEADER}"],
      "env": {"AUTH_HEADER": "Bearer <各自に発行したトークン>"}
    }
  }
}
```

（`mcp-remote` の引数の書式は、最新版の README で確認すること。HTTP 接続には `--allow-http` が必要な場合がある）

---

## 10. 未確定事項（実装中に確認して `docs/DECISIONS.md` に記録する）

| # | 事項 | 確認先 |
|---|---|---|
| 1 | トークンの有効期限、refresh の手順 | アクセス方法.pdf |
| 2 | ~~`erasureIdentifier`（抹消識別）、`nationalPriorityLawCd`（四法コード）などのコード値の意味~~ | 解決済み。`docs/登録マスタコード表.pdf`（コード表05310）・`docs/出願マスタコード表.pdf`（コード表01290）、`docs/DECISIONS.md` 15章参照 |
| 3 | 旧形式の国際出願番号・国際公開番号が API で通るか | 1-14 実装時の疎通確認 |
| 4 | 残回数がリセットされる時刻（JST 0時の想定） | 利用の手引き（第2.0版）、または実際の挙動 |
| 8 | ~~`documentCode`（中間書類コード）のコード表~~ | 解決済み。`docs/第Ⅲ章コード表(C0010-C1570).pdf`（コードINDEX C0840／C0860）、`docs/DECISIONS.md` 16章参照 |

（解決済み：app_progress の項目定義、レスポンス形式＝JSON、HTTPステータスとAPIステータスの対応、番号参照API・PCT国内移行APIの番号書式。いずれも Swagger 定義から確認した）

---

## 11. Phase 2 以降（参考。着手はユーザーの指示を待つ）

- **Phase 2**：JSON 系の API（1-2〜1-7、1-11〜1-14）を追加する。`apis/` に1ファイルずつ追加し、共通処理は `client.py` を使い回す。
- **Phase 3**：Zip内XML（1-8・1-9）。Zip を展開し、XMLタグ構造仕様書（https://ip-data.jpo.go.jp/pages/api_xml_tag.html）に従って本文を抽出する。原本Zipは `/data/files/` に保存し、ツールの結果には書類一覧と本文を返す（`docs/DECISIONS.md` 17章参照）。1-8（3.15節）と 1-9（3.16節）は実装済み。1-10 は対象外とする（`docs/DECISIONS.md` 19章参照）。
- 共通：HTTPS 化、利用者ごとの利用状況レポート。

---

## 参考URL

- API仕様書（Swagger）：https://ip-data.jpo.go.jp/api_guide/api_reference.html
- APIステータスコード：https://ip-data.jpo.go.jp/pages/api_status.html
- コード定義：https://ip-data.jpo.go.jp/pages/api_code_definition.html
- XMLタグ構造仕様書：https://ip-data.jpo.go.jp/pages/api_xml_tag.html
- 利用の手引き（第2.0版）：https://www.jpo.go.jp/system/laws/sesaku/data/document/api-provision/api_handbook_v2.0.pdf
