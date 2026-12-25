# 特許庁 特許情報取得API JSON項目定義

**出典**：
- JSON項目の全体像：https://qiita.com/kenichiro_ayaki/items/fc3d400142d47c9c27b0
  （2026-12-09 WebFetchで取得・整理）
- 各コード値の詳細：ユーザー提供のマスタコード表PDF（`docs/コード表一覧.pdf`・
  `docs/出願マスタコード表.pdf`・`docs/登録マスタコード表.pdf`・
  `docs/引用文献マスタコード表.pdf`・`docs/申請人登録コード表.pdf`・
  `docs/第Ⅲ章コード表(C0010-C1570).pdf`）

Swaggerスキーマ（`docs/openapi/*.json`）や実API疎通確認（`docs/DECISIONS.md`参照）
と合わせて、各APIのJSONレスポンス項目を確認するための補助資料。本リポジトリでの
実装状況（対応モジュール）も付記する。食い違いがある場合は実API疎通確認の結果
（`docs/DECISIONS.md`）を優先する。

---

## API一覧と本リポジトリでの実装状況

| API名称 | エンドポイント | 本リポジトリでの実装 |
|---------|----------------|----------------------|
| 特許経過情報 | `app_progress/{出願番号}` | 実装済み：`apis/patent_progress.py`（`get_patent_progress`） |
| シンプル版特許経過情報 | `app_progress_simple/{出願番号}` | 実装済み：`apis/app_progress_simple.py`（`get_patent_progress_simple`） |
| 特許分割出願情報 | `divisional_app_info/{出願番号}` | 実装済み：`apis/divisional_app_info.py`（`get_divisional_app_info`） |
| 特許優先基礎出願情報 | `priority_right_app_info/{出願番号}` | 実装済み：`apis/priority_right_app_info.py`（`get_priority_right_app_info`） |
| 特許申請人氏名・名称 | `applicant_attorney_cd/{申請人コード}` | 実装済み：`apis/applicant_attorney_cd.py`（`get_applicant_name`） |
| 特許申請人コード | `applicant_attorney/{申請人氏名・名称}` | 実装済み：`apis/applicant_attorney.py`（`get_applicant_code`） |
| 特許番号参照 | `case_number_reference/{種別}/{番号}` | 実装済み：`apis/case_number_reference.py`（`get_case_number_reference`） |
| 特許申請書類 | `app_doc_cont_opinion_amendment/{出願番号}`（Zip） | 実装済み：`apis/app_doc_cont_opinion_amendment.py`（`get_application_documents`） |
| 特許発送書類 | `app_doc_cont_refusal_reason_decision/{出願番号}`（Zip） | 実装済み：`apis/app_doc_cont_refusal_reason_decision.py`（`get_dispatched_documents`） |
| 特許拒絶理由通知書 | `app_doc_cont_refusal_reason/{出願番号}`（Zip） | **対象外**（拒絶理由通知書は `get_dispatched_documents` で取得できる。`docs/DECISIONS.md` 19章） |
| 特許引用文献情報 | `cite_doc_info/{出願番号}` | 実装済み：`apis/cite_doc_info.py`（`get_cite_doc_info`） |
| 特許登録情報 | `registration_info/{出願番号}` | 実装済み：`apis/registration_info.py`（`get_registration_info`） |
| J-PlatPat固定アドレス | `jpp_fixed_address/{出願番号}` | 実装済み：`apis/jpp_fixed_address.py`（`get_jpp_fixed_address`） |
| PCT国内移行情報 | `pct_national_phase_application_number/{種別}/{番号}` | 実装済み：`apis/pct_national_phase_application_number.py`（`get_pct_national_phase_application_number`） |

---

## 共通レスポンス構造（`result`オブジェクト）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `statusCode` | ステータスコード | 文字列 | 3 |
| `errorMessage` | エラーメッセージ | 文字列 | - |
| `remainAccessCount` | 残りアクセス数 | 文字列 | - |
| `data` | 詳細情報 | オブジェクト | - |

---

## 特許経過情報（`app_progress`）／シンプル版（`app_progress_simple`）

### 基本情報フィールド

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `inventionTitle` | 発明名称 | 文字列 | 1000 |
| `filingDate` | 出願日 | 文字列 | 8 |
| `publicationNumber` | 公開番号 | 文字列 | 9 |
| `ADPublicationNumber` | 公開番号（西暦変換） | 文字列 | 10 |
| `nationalPublicationNumber` | 公表番号 | 文字列 | 9 |
| `ADNationalPublicationNumber` | 公表番号（西暦変換） | 文字列 | 10 |
| `publicationDate` | 公開日 | 文字列 | 8 |
| `registrationNumber` | 登録番号 | 文字列 | 7 |
| `registrationDate` | 登録日 | 文字列 | 8 |
| `internationalApplicationNumber` | 国際出願番号 | 文字列 | - |
| `internationalPublicationNumber` | 国際公開番号 | 文字列 | - |
| `internationalPublicationDate` | 国際公開日 | 文字列 | 8 |
| `erasureIdentifier` | 抹消識別 | 文字列 | 2 |
| `expireDate` | 存続期間満了年月日 | 文字列 | 8 |
| `disappearanceDate` | 本権利消滅日 | 文字列 | 8 |

`erasureIdentifier`（コード表05310、登録マスタ）は`docs/登録マスタコード表.pdf`で
全13種の値を入手・実装済み（`codes.ERASURE_IDENTIFIER`、`docs/DECISIONS.md` 15章）。
`"00"`（抹消されていない）・`"01"`（年金不納による抹消）は実データで確認済み。

### `applicantAttorney[]`（申請人・代理人情報）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicantAttorneyCd` | 申請人コード | 文字列 | 9 |
| `repeatNumber` | 繰返番号 | 文字列 | - |
| `name` | 申請人氏名・名称 | 文字列 | 1000 |
| `applicantAttorneyClass` | 出願人・代理人識別（`1`=出願人、`2`=代理人） | 文字列 | 1 |

`applicantAttorneyClass`は本リポジトリの`codes.APPLICANT_ATTORNEY_CLASS`で実装済み。

### `priorityRightInformation[]`（優先権基礎情報）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `parisPriorityApplicationNumber` | パリ条約優先権出願番号 | 文字列 | 20 |
| `parisPriorityDate` | パリ条約優先権主張日 | 文字列 | 8 |
| `parisPriorityCountryCd` | パリ条約優先権国コード | 文字列 | 2 |
| `nationalPriorityLawCd` | 国内優先権四法コード | 文字列 | 1 |
| `nationalPriorityApplicationNumber` | 国内優先権出願番号 | 文字列 | 8 |
| `nationalPriorityInternationalApplicationNumber` | 国内優先権国際出願番号 | 文字列 | 12 |
| `nationalPriorityDate` | 国内優先権主張日 | 文字列 | 8 |

`nationalPriorityLawCd`（コード表01290、出願マスタ(特実)）は`docs/出願マスタコード表.pdf`で
全5種の値を入手・実装済み（`codes.NATIONAL_PRIORITY_LAW_CD`、`docs/DECISIONS.md` 15章）。
`1`=特許、`2`=実用新案、`3`=意匠、`4`=商標、`9`=その他・共通。実データでの値確認は未実施。

### `parentApplicationInformation`（原出願情報）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `parentApplicationNumber` | 原出願番号 | 文字列 | 10 |
| `filingDate` | 出願日 | 文字列 | 8 |

### `divisionalApplicationInformation[]`（分割出願群情報）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `publicationNumber` | 公開番号 | 文字列 | 9 |
| `ADPublicationNumber` | 公開番号（西暦変換） | 文字列 | 10 |
| `nationalPublicationNumber` | 公表番号 | 文字列 | 9 |
| `ADNationalPublicationNumber` | 公表番号（西暦変換） | 文字列 | 10 |
| `registrationNumber` | 登録番号 | 文字列 | 7 |
| `internationalApplicationNumber` | 国際出願番号 | 文字列 | - |
| `internationalPublicationNumber` | 国際公開番号 | 文字列 | - |
| `erasureIdentifier` | 抹消識別 | 文字列 | 2 |
| `expireDate` | 存続期間満了年月日 | 文字列 | 8 |
| `disappearanceDate` | 本権利消滅日 | 文字列 | 8 |
| `divisionalGeneration` | 分割出願の世代 | 文字列 | - |

### `bibliographyInformation[]`（書類一覧）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `numberType` | 番号種別（`01`=出願、`02`=公開、`03`=公表、`06`=登録、`07`=審判） | 文字列 | 2 |
| `number` | 番号 | 文字列 | 20 |
| `documentList` | 書類一覧配列 | 配列 | - |

`numberType`は本リポジトリの`codes.NUMBER_TYPE`で実装済み（記事記載より多い値を
Swagger定義から確認済み：`04`=再公表番号、`05`=公告番号、`08`=出訴事件番号、
`09`=優先権主張国・番号、`10`=国際出願番号、`11`=国際公開番号、`12`=国際登録番号、
`90`=庁内整理番号も存在する）。

### `documentList[]`内フィールド

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `legalDate` | 受付日・発送日・作成日 | 文字列 | 8 |
| `irirFlg` | IB書類フラグ | 文字列 | 1 |
| `availabilityFlag` | 書類実体有無 | 文字列 | 1 |
| `documentCode` | 中間書類コード | 文字列 | 7 |
| `documentDescription` | 書類名 | 文字列 | 40 |
| `documentNumber` | 書類番号 | 文字列 | 11 |
| `versionNumber` | バージョン番号 | 文字列 | 4 |
| `documentSeparator` | 書類識別 | 文字列 | 1 |
| `numberOfPages` | ページ数 | 文字列 | 5 |
| `sizeOfDocument` | ドキュメントサイズ | 文字列 | 6 |

`irirFlg`・`availabilityFlag`・`documentSeparator`は本リポジトリの
`codes.IB_DOCUMENT_FLAG`／`codes.DOCUMENT_EXISTENCE`／`codes.DOCUMENT_SEPARATOR`で
実装済み（2026-12-09実API疎通確認で確定、`docs/DECISIONS.md` 6章参照）。

`documentCode`（中間書類コード）は、ユーザー提供の`docs/第Ⅲ章コード表(C0010-C1570).pdf`
のコードINDEX C0840（中間コード・審査）／C0860（中間コード・登録）で全1,357件を
入手・実装済み。件数が多いため`codes.py`ではなく`document_codes.py`（SQLite参照、
`data/document_codes.sqlite`）で保持する（`docs/DECISIONS.md` 16章参照）。

---

## 特許分割出願情報（`divisional_app_info`）

`app_progress`のサブセット。`applicationNumber`・`parentApplicationInformation`・
`divisionalApplicationInformation`で構成（フィールド定義は上記と同じ）。

## 特許優先基礎出願情報（`priority_right_app_info`）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `priorityRightInformation` | 優先権基礎情報配列 | 配列 | - |

`priorityRightInformation`の内容は上記「`priorityRightInformation[]`」参照。

## 特許申請人氏名・名称（`applicant_attorney_cd`）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicantAttorneyName` | 申請人氏名・名称 | 文字列 | 1000 |

## 特許申請人コード（`applicant_attorney`）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicantAttorney[]` | 申請人配列 | 配列 | - |
| `applicantAttorney[].applicantAttorneyCd` | 申請人コード | 文字列 | 9 |
| `applicantAttorney[].name` | 申請人氏名・名称 | 文字列 | 1000 |

## 特許番号参照（`case_number_reference`）

### kind指定方式

| 指定したい種別 | `kind`の値 |
|-------------|--------|
| 出願番号 | `application` |
| 公開・公表番号 | `publication` |
| 登録番号 | `registration` |

### レスポンスフィールド

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `publicationNumber` | 公開番号（西暦） | 文字列 | 10 |
| `nationalPublicationNumber` | 公表番号（西暦） | 文字列 | 10 |
| `registrationNumber` | 登録番号 | 文字列 | 7 |

本リポジトリの`CaseNumberReferenceData`は上記に加え
`internationalPublicationNumber`も保持する（Swagger定義由来）。

## 特許引用文献情報（`cite_doc_info`）

### 基本構成

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `patentDoc` | 特許文献情報配列 | 配列 | - |
| `nonPatentDoc` | 非特許文献情報配列 | 配列 | - |

`patentDoc`／`nonPatentDoc`は実際には配列（記事・Swaggerとも一致。2026-12-09実API疎通
確認で確定、`docs/DECISIONS.md` 8章参照）。

### `patentDoc[]`（特許文献）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `draftDate` | 起案日 | 文字列 | - |
| `citationType` | 引用種別コード（コード表07010） | 文字列 | - |
| `citationOrder` | 引用順番（記事に記載なし、Swagger定義で確認済み） | 文字列 | - |
| `documentNumber` | 文献番号（コード表07020〜07050） | 文字列 | - |

### `nonPatentDoc[]`（非特許文献）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `draftDate` | 起案日 | 文字列 | - |
| `citationType` | 引用種別コード（コード表07010） | 文字列 | - |
| `citationOrder` | 引用順番 | 文字列 | - |
| `documentType` | 文献分類（コード表07060。例：`WWD`＝国内図書館） | 文字列 | - |
| `authorName` | 著者/翻訳者名 | 文字列 | - |
| `paperTitle` | 論文名/タイトル | 文字列 | - |
| `publicationName` | 刊行物名 | 文字列 | - |
| `issueCountryCd` | 発行国コード（コード表07070。例：`JP`＝日本） | 文字列 | - |
| `publisher` | 発行所／発行者 | 文字列 | - |
| `issueDate` | 発行／受入年月日 | 文字列 | - |
| `issueDateType` | 年月日フラグ（コード表07080） | 文字列 | - |
| `issueNumber` | 版数／巻／号数 | 文字列 | - |
| `citationPages` | 引用頁 | 文字列 | - |

**コード表07010／07060／07070／07080の詳細**は`docs/引用文献マスタコード表.pdf`を
`codes.py`（`CITATION_TYPE`／`CITE_DOC_CLASSIFICATION`／`ISSUE_COUNTRY_CD`／
`ISSUE_DATE_TYPE`）に実装済み。実データ検証結果は`docs/DECISIONS.md` 14章参照。

**記事とコード表PDFの記述の食い違い**：この記事では`issueDateType`の`1`を
「年月日」と簡潔に説明しているが、`docs/引用文献マスタコード表.pdf`（コード表07080）
では`1`＝「発行日」、`2`＝「受入日」、`3`＝「掲載日」、`4`＝「検索日」と4値に分かれて
定義されている。出願番号JP2025090552の実データでも`issueDateType="1"`のとき
`issueDate`は書籍の発行日（`20211130`）だったため、PDFコード表の「発行日」の方を
採用している（`codes.ISSUE_DATE_TYPE`参照）。

## 特許登録情報（`registration_info`）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `applicationNumber` | 出願番号 | 文字列 | 10 |
| `filingDate` | 出願日 | 文字列 | 8 |
| `registrationNumber` | 登録番号 | 文字列 | 7 |
| `registrationDate` | 登録日 | 文字列 | 8 |
| `decisionDate` | 査定日 | 文字列 | 8 |
| `appealTrialDecisiondDate` | 審決日 | 文字列 | 8 |
| `rightPersonInformation[]` | 権利者情報配列 | 配列 | - |
| `rightPersonInformation[].rightPersonCd` | 権利者コード | 文字列 | 9 |
| `rightPersonInformation[].rightPersonName` | 権利者氏名・名称 | 文字列 | 1000 |
| `inventionTitle` | 発明の名称 | 文字列 | 1000 |
| `numberOfClaims` | 請求項の数 | 文字列 | - |
| `expireDate` | 存続期間満了年月日 | 文字列 | 8 |
| `nextPensionPaymentDate` | 次期年金納付期限 | 文字列 | - |
| `lastPaymentYearly` | 最終納付年分 | 文字列 | - |
| `erasureIdentifier` | 本権利抹消識別 | 文字列 | - |
| `disappearanceDate` | 本権利抹消日 | 文字列 | 8 |
| `updateDate` | 更新日付 | 文字列 | 8 |

権利の状態は、`app_progress`と同じ`erasureIdentifier`／`disappearanceDate`の判定ロジック
（`docs/DECISIONS.md` 10章）で `summary.rightsStatus` に要約する。

## J-PlatPat固定アドレス（`jpp_fixed_address`）

| フィールド | 説明 | データ型 | サイズ |
|-----------|------|---------|--------|
| `URL` | J-PlatPatの固定アドレス | 文字列 | - |

本リポジトリでは、このAPI自体を呼ばずに出願番号からローカルでURLを組み立てる方式も
実装している（`apis/_common.py`の`build_jplatpat_url`、`docs/DECISIONS.md` 9章参照）。

---

## 共通の注釈（記事より）

- 日付形式：`YYYYMMDD`（例：`20200122`）
- 出願番号形式：西暦4桁＋年間通番6桁（例：`2020008423`）
- XMLファイル（申請書類ダウンロード系API）はShift_JISエンコード
- JSONレスポンスはUTF-8エンコード
- ドキュメントコード・各種コード値の詳細は別途マスタ定義（`docs/引用文献マスタコード表.pdf`
  等）を参照する必要がある
