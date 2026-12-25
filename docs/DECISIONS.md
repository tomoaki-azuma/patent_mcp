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

- パッケージ管理は `uv`（SPEC.md通り）。公式インストーラで導入する。
- Python 3.12.16 を `uv python install` で導入し、`.python-version` で固定。
- 特定のPCやOSで動かすことを前提にしない（2026-12-25、ユーザー判断により変更。以前はLAN内の特定のサーバーを前提としていた）。Docker（docker compose）が動く環境であればよい。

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
→ 2026-12-09、14章の通りコード表を入手し実装済み。

---

## 9. J-PlatPat固定アドレスURLの規則（出願番号からのローカル生成）

**事象**：当初は`get_jpp_fixed_address` API（特許庁APIを1回消費する）を呼ばないと
J-PlatPatの固定URLが得られない前提だった。ユーザーから「出願番号が分かればURLを
生成できる法則があるのでは」との指摘があり、2026-12-09にブラウザでJ-PlatPatの簡易検索
画面から「URL」機能（各検索結果行の固定アドレスコピー機能）を実機検証した。

**確認結果**：固定URLは以下の形式で、出願番号（西暦4桁＋通番6桁）から機械的に
組み立てられることを確認した。

```
https://www.j-platpat.inpit.go.jp/c1801/PU/JP-{出願年4桁}-{出願番号6桁}/{法域コード}/ja
```

- 法域コードは特許＝`10`、実用新案＝`20`（実機検証で確認。意匠・商標は未検証）。
  本リポジトリの出願番号系ツールは`normalize_application_number`が実用新案・意匠の
  番号を明示的に拒否するため、扱うのは常に特許（`10`）のみで良い。
- 検証に使った5件（ユーザー提示）：JP2018045864A→特願2018-045864、
  JP2016047852A→特願2015-257722、JP2018513005A→特願2017-553378（PCT国内移行の
  特表番号も同じ形式）、JP2018200979A→特願2017-105691、JP2025001069U→実願2025-001069
  （これのみ法域コード`20`）。いずれも生成したURLに実際にブラウザでアクセスし、
  正しい案件の「文献固定アドレス用結果一覧」ページが表示されることを確認済み。

**重要な制約**：このURLは**出願番号基準**であり、公開番号・公表番号・登録番号からは
直接生成できない。検証中、同じ数字列（例：045864）が「ある年の出願番号の下6桁」としても
「別案件の公開番号の下6桁」としても存在し、J-PlatPat検索で2件以上ヒットするケースが
複数回発生した。公開番号→出願番号の変換は機械的な数値の読み替えでは成立せず、
一意に決まらない場合もありうるため、`case_number_reference`等のAPIによる変換を
省略することはできない。

**対応（ユーザー了承の実装方針）**：
- 新規のURL生成専用MCPツールは追加しない。
- 出願番号を扱う既存ツール（`fetch_progress`経由の全API、および
  `case_number_reference`／`pct_national_phase_application_number`）の成功時`message`に、
  レスポンスに含まれる（または入力から正規化済みの）出願番号からローカルで組み立てた
  固定URLを直接埋め込む（`apis/_common.py`の`build_jplatpat_url`／`jplatpat_hint`）。
  これにより`get_jpp_fixed_address`（400回/日のクオータを消費するAPI）を呼ばずに
  URL案内ができる。
- `get_jpp_fixed_address`自体は撤去しない。非公式なURL規則はJPO側の仕様変更で
  壊れる可能性があるため、ローカル生成が信頼できなくなった場合のフォールバック・
  検証手段として維持する。

**リスク**：この規則はJPOが公式に文書化したものではなく、実機観察に基づく。
J-PlatPatのリニューアル等でURL形状が変更された場合、案内するURLが404になる
可能性がある。定期的な実機確認が望ましい。

---

## 10. summaryの`rightsStatus`：`disappearanceDate`があれば「権利消滅」と言い切る

**事象**：`_build_rights_status`は従来、`erasureIdentifier`か`disappearanceDate`の
どちらかに値があれば一律「権利は消滅・抹消している可能性があります」という曖昧な
表現を返していた。ユーザーから、実際の案件（抹消識別`01`・本権利消滅日
`2022-11-22`が入っているケース）で確認したところ実態と合っていたが、
「権利消滅（2022-11-22）」のように言い切ったほうが分かりやすい、との指摘を受けた。

**対応**：`disappearanceDate`（本権利消滅日）はSPEC.md上も意味が確定しているフィールド
（9章の`erasureIdentifier`とは異なり未確定事項に挙がっていない）のため、値が入っていれば
確定的に`権利消滅（{disappearanceDate_iso}）`と表示するよう変更した。`erasureIdentifier`
単体（`disappearanceDate`が空）のみ値がある場合は、コード値の意味が依然未確定
（#2参照）なため、従来通り「可能性があります」という曖昧な表現のまま残す。
`erasureIdentifier`自体の値（"01"等）をコード表的に解釈するわけではないので、
上の未解決事項#2の状態（未確認）は変わらない。

**追記（2026-12-09、実API疎通確認）**：上記の対応には不具合があった。
`erasureIdentifier`が`"00"`という**空でない文字列**の場合、Pythonの`if data.get(...)`
だけでは真と判定されてしまい、実際には抹消されていない案件まで「抹消されている
可能性があります」と誤表示していた。ユーザー提供の出願番号**特願2019-097535**
（特許第6773840号「カラオケシステム」、株式会社第一興商、登録日2020-10-05、
存続期間満了日2039-05-24、2026年時点でも年金納付書・年金領収書が発行され続けている
生きている特許）を実際に`get_patent_progress`で取得したところ`erasureIdentifier="00"`・
`disappearanceDate=""`だったことから、**`"00"`は「抹消なし」を意味する値**と判明した。
`_build_rights_status`を、`erasureIdentifier`が`""`または`"00"`（`_ERASURE_IDENTIFIER_NONE_VALUES`）
の場合は「抹消なし」として扱うよう修正した。`"00"`／`""`以外の値の意味は依然未確定
（上の未解決事項#2は変わらず）。

**「みなし取下げ」（特許法48条の3第4項）の判定は未実装**：別途ユーザーから、ある案件で
出願審査請求がなされないまま出願から3年が経過し「みなし取下げ」になったにもかかわらず、
`rightsStatus`が「審査・手続中と見られます」と表示された、との報告があった。この判定を
実装するには、みなし取下げになった実際の案件の`bibliographyInformation[].documentList`
の中身（審査請求書が無いこと、どのdocumentCode／documentDescriptionでそれと分かるか）を
確認する必要があるが、今回実地確認した特願2019-097535は正常に登録済みの案件で
みなし取下げの実例ではなかったため、未着手。みなし取下げになった実際の出願番号が
得られ次第、対応する。

---

## 11. 出願番号指定系ツールでの公開番号の自動変換

**事象**：ユーザーからのフィードバックで、`get_patent_progress`等の経過情報系ツールに
公開番号（例：`JP2018045864A`）を渡すと形式エラーになり、`get_case_number_reference`で
事前に出願番号を調べてから照会する、という2手順が必要だった。手順を1つ減らしたい、
との要望。

**対応（ユーザー了承の実装方針）**：`fetch_progress`経由のツールで、引数が出願番号として
解釈できない場合は公開番号として解釈を試み、解釈できれば内部で`case_number_reference`
（kind="publication"）を呼んで出願番号に変換してから本来のAPIを呼ぶように変更した
（`apis/_common.py`の`_resolve_application_number`）。

**アクセス回数への影響**：出願番号を直接渡した場合は従来通り1回のまま。公開番号を
渡した場合のみ`case_number_reference`の呼び出し（1回）が追加され、合計2回になる
（ユーザー確認済み、2026-12-09）。登録番号の自動変換は対象外とした
（`case_number_reference`はkindごとに別エンドポイントがあり、登録番号からの変換も
技術的には同様に可能だが、今回要望があったのは公開番号のみのため、スコープを広げない）。

**実装上の注意**：`case_number_reference.py`は`_common.py`の`jplatpat_hint`／`now_iso`に
依存しているため、`_common.py`から`case_number_reference.py`をトップレベルでimportすると
循環参照になる。関数内（呼び出し時）の遅延importで回避した。

---

## 12. キャッシュが古いenrich／message結果を返し続けていた不具合の修正

**事象**：ユーザー報告で、`get_patent_progress`系ツールの`message`末尾にJ-PlatPat固定
URL（9章で実装）が入っていないケースがあった。原因を調査したところ、
`fetch_progress`の旧実装は**API呼び出し結果の完全なペイロード（`message`・
enrich済み`data.summary`を含む）をそのままSQLiteキャッシュに保存**しており、
キャッシュTTL（既定24時間）の間はコード側のenrich／メッセージ生成ロジックを
変更しても、既にキャッシュ済みの出願番号への再問い合わせには反映されなかった。
9章（J-PlatPat URL埋め込み）や10章（`rightsStatus`表示改善）の変更は、この
キャッシュに阻まれて実運用には反映されていなかったことになる。

**対応**：キャッシュには**APIレスポンスの生データ（`raw_data`、enrich前）のみ**を
保存するよう変更した。`enrich`と`_success_message`（J-PlatPat URL案内を含む）は、
API経由・キャッシュ経由のどちらでも`_build_success_payload`を通して**毎回**
計算し直す。これにより、enrichやメッセージ生成ロジックを変更すれば、既にキャッシュ
済みの出願番号でも次回問い合わせ時から新ロジックの結果が返るようになる。

**移行**：`raw_data`キーを持たない旧形式のキャッシュ行（この変更より前に保存された
もの）はキャッシュミス扱いとし、無視して特許庁APIを呼び直す（1回だけ余分に
消費するが、以降は新形式で保存され直す）。DBのマイグレーションや一括削除は
行っていない。

**教訓**：今後も`enrich`・`_success_message`・`_build_rights_status`等の表示ロジックを
変更する際は、「変更後すぐに反映されるか（＝生データ以外をキャッシュしていないか）」を
確認すること。

---

## 13. message末尾にURLが入らない件の再発と、トップレベル`jplatpat_url`キーの新設

**事象**：12章でキャッシュ不具合を修正した後も、ユーザーから「最後にURLが出ないのは
変わっていなかった」との報告があった。調査の結果、2つの要因が判明した。

1. **`case_number_reference`・`pct_national_phase_application_number`は12章の修正が
   及んでいなかった**：この2APIは`fetch_progress`を使わない専用の取得フロー
   （「kind＋案件番号」の2パラメータを取るため）を持っており、12章では
   `_common.fetch_progress`側しか直していなかった。この2APIは相変わらず
   `message`込みの完全なpayloadをそのままキャッシュしており、ロジック変更前に
   キャッシュ済みの番号への再問い合わせでは古い`message`（URLなし）が返り続けていた。
2. **`message`という自然文に情報を載せる設計そのものの脆さ**：ユーザー（＝呼び出し側の
   LLM）が`message`の文言を読み飛ばして要約してしまえば、実際にはURLが入っていても
   最終的な回答には出てこない。

**対応**：
- `case_number_reference.py`・`pct_national_phase_application_number.py`のキャッシュも、
  `fetch_progress`と同様に生データ（`raw_data`）のみを保存し、`message`・`jplatpat_url`は
  毎回組み立て直す方式に直した（共通ヘルパー`apis/_common.py`の
  `build_reference_success_payload`／`quota_block_from_status`を新設し、両ファイルで共有）。
  旧形式（`raw_data`キーを持たない）キャッシュは無視してAPIを呼び直す（12章と同じ移行戦略）。
- ユーザー提案により、**全ツールの返却JSONのトップレベルに`jplatpat_url`キー**
  （成功時はURL文字列、それ以外は`None`）を常に持たせるようにした。`message`の自然文に
  頼らず、呼び出し側が構造化データとして確実にURLを取得できるようにするため。
  `_build_success_payload`・`build_reference_success_payload`・`fetch_progress`内の全エラー
  分岐（validation／quota超過／API失敗／not_found）のそれぞれに追加した。

**教訓**：`fetch_progress`経由のAPIと専用フローのAPI（`case_number_reference`／
`pct_national_phase_application_number`）は見た目が似ているため、片方だけ修正して
もう片方を見落とすミスが今回も起きた。今後similar な共通ロジック変更をする際は、
`grep -rn "fetch_case_number_reference\|fetch_pct_national_phase"`等で専用フロー側の
ファイルも必ず確認すること。

---

## 14. cite_doc_infoのコード表07010／07060／07070／07080を入手・実装

**事象**：ユーザーが`docs/引用文献マスタコード表.pdf`（JPOの「コード内容説明表」、
コードINDEX 07010・07020・07030・07040・07050・07060・07070・07080を含む、全20ページ）
を用意してくれた。8章・未解決事項#7で「未入手」としていたコード表の内容が判明した。

**内容**：
- 07010（引用種別、`citationType`）：異議申立／拒絶理由／拒絶査定／特許査定・登録査定／
  国際調査報告／無効審判関連／審判関連等、全40種のコード（2桁数字または`R`+数字）。
- 07020〜07050（引用文献番号）：`documentNumber`の構成ルール（国内特許文献／外国特許
  文献／非特許文献で桁数・構成が異なる）。コード→名称の単純な対応表ではなく番号の
  構造定義のため、今回は`codes.py`への変換テーブル化は行わず、`documentNumber`は
  元の値のまま返す方針を維持。
- 07060（引用文献分類、`documentType`）：国内カタログ／外国図書館／ダーウェント等14種。
- 07070（国県コード、`issueCountryCd`）：都道府県コード（00〜47、99＝データエントリー
  エラー）＋国・地域コード（AA〜ZZ、312件）。
- 07080（年月日フラグ、`issueDateType`）：発行日／受入日／掲載日／検索日の4種。

**実データでの検証**：前回（8章）実API確認済みの出願番号JP2016182538で`get_cite_doc_info`
を再度呼び出し（2026-12-09、追加で1回アクセス消費）、`patentDoc[].citationType`が
実際に`"19"`（拒絶理由）・`"89"`（拒絶理由・先行技術）・`"22"`（拒絶査定）という値で
返ってくることを確認した。これは07010のコード表と完全に一致する。この案件には
`nonPatentDoc`が無かったため、この時点では`documentType`／`issueCountryCd`／
`issueDateType`は実データでの値検証ができていなかった。

その後、ユーザーから非特許文献を含む案件として出願番号**特願2025-090552**を教えて
もらい、追加で実API確認（2026-12-09、追加で1回アクセス消費）を行った。
`nonPatentDoc[]`に実際に以下の値が含まれており、すべてコード表と一致することを確認した。

- `documentType`: `"WWD"` → `documentType_name`: `"国内図書館"`
- `issueCountryCd`: `"JP"` → `issueCountryCd_name`: `"日本"`
- `issueDateType`: `"1"` → `issueDateType_name`: `"発行日"`

これにより、`citationType`・`documentType`・`issueCountryCd`・`issueDateType`の
4項目すべてが実データで検証済みとなった（Swagger定義とコード表番号の対応関係だけに
頼っていた状態から、実データでの裏付けが取れた状態に進んだ）。

**対応**：`codes.py`に`CITATION_TYPE`（07010）・`CITE_DOC_CLASSIFICATION`（07060）・
`ISSUE_COUNTRY_CD`（07070）・`ISSUE_DATE_TYPE`（07080）を追加し、
`apis/cite_doc_info.py`の`enrich_cite_doc_info_data`で`add_code_name`により
`*_name`を併記するようにした。未知の値（コード表に無い値）は`code_name`がNoneを
返すため、従来通り元の値のまま変換されない。

**国県コードの名称表記の注意**：`ISSUE_COUNTRY_CD`の値はPDFの「略称名」列を採用して
おり、都道府県コードは「東京」のように略称にしている（正式名称「東京都」ではない）。
同一国に複数コードがある場合（1978年以前の旧コード等、例：`CB`/`CD`はいずれも
「コンゴ民主共和国」）はPDF記載の略称名をそのまま採用しており、新コードと旧コードを
区別する情報は名称には含めていない。

---

## 15. `erasureIdentifier`／`nationalPriorityLawCd`のコード表を入手・実装

**事象**：ユーザーが`docs/コード表一覧.pdf`（JPOの全マスタのコードINDEX目次、23ページ）・
`docs/出願マスタコード表.pdf`（177ページ）・`docs/登録マスタコード表.pdf`（106ページ）・
`docs/申請人登録コード表.pdf`（2ページ）を用意してくれた。未解決事項#2（`erasureIdentifier`／
`nationalPriorityLawCd`のコード値の意味）の解決に使えないか調査した。

**手順**：177〜106ページの巨大なPDFを全ページ読むのは非効率なため、`pdftotext -layout`で
全文テキスト化し、`grep`でコードINDEX番号・キーワード（「抹消識別」「四法コード」）を
検索して該当ページを特定してから、そのページだけ画像として`Read`した。

**判明した内容**：

- **`erasureIdentifier`（抹消識別）はコード表05310（5. 登録マスタ）**に対応。
  「登録（権利）を抹消した理由を表す」という説明も、既存の実データ確認結果
  （特願2019-097535＝`"00"`で登録済み生存中、ユーザー報告の特許第7545193号＝`"01"`で
  権利消滅2022-11-22）と整合する。全13種のコード値：

  | コード | 意味 |
  |---|---|
  | `00` | 抹消されていない |
  | `01` | 年金不納による抹消 |
  | `02` | 存続期間満了による抹消 |
  | `03` | 放棄による抹消 |
  | `04` | 無効審判の確定による抹消 |
  | `05` | 取消審判確定による抹消 |
  | `06` | 更新無効審判の確定による抹消 |
  | `07` | 猶予の特許・登録料不納による抹消 |
  | `08` | 分割済み |
  | `12` | その他 |
  | `13` | 欠号 |
  | `14` | 出願却下 |
  | `15` | 付与後異議による抹消 |

- **`nationalPriorityLawCd`（四法コード）はコード表01290（1. 出願マスタ(特実)）**に対応。
  「出願が特許、実用新案、意匠登録、商標登録のいずれに対してなされたかの識別」という
  説明が、`priorityRightInformation`の「国内優先権四法コード」という項目名と完全に
  一致する。

  | コード | 意味 |
  |---|---|
  | `1` | 特許 |
  | `2` | 実用新案 |
  | `3` | 意匠 |
  | `4` | 商標 |
  | `9` | その他・共通 |

**実データでの検証状況**：`erasureIdentifier`は`"00"`・`"01"`を実データで確認済み
（10章参照）。それ以外の値（`"02"`〜`"15"`）および`nationalPriorityLawCd`は、コード表の
記述を実装に反映したのみで、実データでの値確認はできていない。

**対応**：`codes.py`に`ERASURE_IDENTIFIER`（05310）・`NATIONAL_PRIORITY_LAW_CD`（01290）
を追加し、以下に適用した。
- `erasureIdentifier`：`apis/_common.py`の`enrich_progress_data`（app_progress／
  app_progress_simpleのトップレベル・`divisionalApplicationInformation[]`）、
  `apis/divisional_app_info.py`の`divisionalApplicationInformation[]`
- `nationalPriorityLawCd`：`apis/_common.py`の`enrich_progress_data`、
  `apis/priority_right_app_info.py`の`priorityRightInformation[]`

さらに、`_build_rights_status`（`summary.rightsStatus`）を全面的に改善し、
`erasureIdentifier`がコード表に載っている値であれば、`disappearanceDate`が無くても
具体的な抹消理由（例：「権利消滅（年金不納による抹消）」）で確定的に言い切るように
変更した。コード表に無い未知の値のときのみ、従来通り曖昧な「可能性があります」
表現に留める。

**`documentCode`（中間書類コード）は当時は未解決**：`documentCode`の実際の値
（`A63`／`A131`／`A02`等）に対応するコード表は、今回入手した4つのPDFには見当たらな
かった（出願マスタの01420「書類種別」は`0`〜`8`／`P`／`L`の1桁コードで、`documentCode`
とは異なる体系）。別のマスタ（JPOの「書類コード一覧」等）が必要と見られたが、
→ 2026-12-10、16章の通り`docs/第Ⅲ章コード表(C0010-C1570).pdf`（コードINDEX
C0840／C0860）で解決した。

---

## 16. `documentCode`（中間書類コード）マスタを入手・実装（SQLite化）

**事象**：15章で「別のマスタが必要」としていた`documentCode`について、ユーザーが
`docs/第Ⅲ章コード表(C0010-C1570).pdf`（JPOの「整理標準化データコード表」、全108ページ、
コードINDEX C0010〜C1570）を用意してくれた。この中の**C0840（中間コード・審査、
出願関係書類の識別）**と**C0860（中間コード・登録、登録関係書類の識別）**が
`documentCode`の定義そのものだった。

**規模**：C0840が362項目（10ページ）、C0860が999項目（25ページ）と、これまでの
コード表（最大でも312件）とは桁違いに大きい。全ページを画像として目視転記するのは
時間・ツール呼び出し回数・転記ミスのリスクの観点で非効率と判断し、ユーザー了承の上で
方針転換した：`pdftotext -layout`で全文テキスト化し、Pythonの正規表現で自動パースする。

**パースの要点**：
- PDFのセル結合（1コードに「特許向け」「実用新案向け」の2つの意味が割り当たる行）が、
  テキスト抽出時に「意味１行→コード行→意味２行」の順に崩れるため、`code_only`
  （項番＋コードのみの行）を見つけたら前後の「意味のみ」行にそのコードを遡及的に
  割り当てる2パス処理を実装。
- 「特」「実」列が●かどうかは、テキスト中の●の文字位置がヘッダー行の「特」「実」の
  列位置に近いかどうかで判定（C0840は特＝61文字目／実＝65文字目、C0860は特＝50文字目／
  実＝54文字目。ヘッダー行から動的に算出）。
- `〃`（同上記号、実用新案側の行で特許側と同じ意味を示す）は、直前の有効な意味で
  置換する後処理を実装。
- 本リポジトリは特許出願の出願番号のみ扱う（`normalize_application_number`が実用新案を
  拒否する）ため、1コードに特許向け・実用新案向け両方の意味がある場合は特許向けを採用。
- C0840とC0860の両方に存在する5コード（`A01`／`A045`／`A26`／`A28`／`A29`）は、
  表記ゆれ程度の違い（「特許査定」と「特許査定書」等）しかないため、C0840（審査）側の
  表記を優先し、重複を除去。

**最終結果**：重複なし1,357件のコード表を`src/patent_mcp/data/document_codes.csv`
（人間が読めるソース）として保存し、`scripts/build_document_codes_db.py`で
`src/patent_mcp/data/document_codes.sqlite`（アプリが参照する読み取り専用DB）を生成。
`uv build`で生成したwheelに`data/`配下のファイルが自動的に含まれることを確認済み
（`uv_build`バックエンドの既定動作、追加設定不要）。

**実データでの検証**：これまでの実データ確認（特願2019-097535等）で観測した
`documentCode`全8種（`A01`＝特許査定、`A61`＝登録料納付、`A621`＝出願審査請求書、
`A63`＝特許願、`R100`＝特許料納付書、`R150`＝特許証、`R20`＝特許料納付書、
`R250`＝年金領収書、年金領収書（分納））が、すべてこのコード表と完全一致することを
確認した。

**対応**：`document_codes.py`新設（SQLite読み取り専用アクセス、
`get_document_code_name(code)`）。コード数が1,357件と多いため、他のコード表のように
`codes.py`の辞書リテラルにはせず、別モジュール・別ファイルで管理する設計とした
（ユーザー提案）。`apis/_common.py`に`add_document_code_name`を追加し、
`enrich_progress_data`の`documentList`処理で`documentCode`に`*_name`を併記する。

**未検証の点**：SQLiteデータはpdftotext経由の自動抽出であり、目視での全件検証は
行っていない（1,357件は非現実的）。上記8種の実データ一致とサンプル抽出での
目視確認は行ったが、転記ミス（特に複雑な継続行パターン）が残っている可能性は
否定できない。疑わしい値が見つかった場合は`src/patent_mcp/data/document_codes.csv`
を直接確認・修正し、`scripts/build_document_codes_db.py`を再実行すること。

---

## 17. 特許申請書類（app_doc_cont_opinion_amendment）の実装判断

**日付**：2026-12-25

**SPEC.md 11章からの変更**：当初は「ツールの結果には要約とファイル参照を返す」としていたが、
各PCのClaude Desktopからはサーバー内の `/data/files/` を開けず、参照だけでは本文を読めない。
そのため、書類一覧 → 本文の2段階で中身を返す方式にした（ユーザー確認済み）。画像は位置と
ファイル名のみを返す（同上）。

**実API疎通確認**：特願2016-182538で1回呼び出した。意見書（A53）と手続補正書（A523）が
1件ずつ返り、次の点を確認した。
- `Content-Type` は `application/zip`。残回数は返らない。
- Zip直下に `A53_52001673769/JPOXMLDOC01-jpbibl.xml` の形で入る。Swaggerの図にある外側の
  フォルダ（`docContOpinionAmendment_…`）は無い。実装はどちらでも読める。
- XMLはShift_JISで、`xmlns:jp="http://www.jpo.go.jp"` の宣言がある。
- 補正対象書類の書類コード `A16333`（特許請求の範囲）は、16章のコード表に無かった。書類名は
  `jp:kind-of-document` 属性から決め、属性が無いときだけコード表を引く。

**コード表の補完**：ユーザー提供の `docs/4-01コード表.pdf`（コードINDEX 01640「中間コード（出願
マスタ）」の手続書類・発送書類・庁内書類、PDF 93〜120ページ）で、`A6333`＝特許請求の範囲、`A6343`＝外国語特許請求の
範囲と確認した。続けて同じ表と突き合わせ、特許向け（「特」欄に●）で未収録だった「英字1字＋
数字」のコード23件（`A511`手続補完書、`A917`回復理由書等）と、英字を含む国際出願（PCT）関係の
73件（`AIB210`国際調査報告、`AAP101`願書等。PDF 101〜103ページ）も `document_codes.csv` に
追加した（計1,455件。追加した98件の `source_index` は `01640`）。
16章の元PDFが手元に無いため、元の表に無かったのか抽出漏れなのかは確認できていない。

**残回数の不具合修正**：`QuotaManager.get_status` は、APIが返した残回数を取得日に関係なく
使っていた。そのため残回数0が一度保存されると、翌日以降も事前ブロックが解除されなかった
（APIを呼ばないので値も更新されない）。当日に取得した値だけを使うように直した。全APIに影響する。

**参考資料の復元**：コミット5efe28eで削除した仕様書・DTDのうち、意見書と手続補正書の分を
`docs/xml_spec/` に戻した。発送書類の分は18章で戻した。

---

## 18. 特許発送書類（app_doc_cont_refusal_reason_decision）の実装判断

**日付**：2026-12-25

- 返し方は17章と同じ「一覧 → 本文」の2段階にした。取得・保存・一覧／本文の組み立ては
  `apis/_document_files.py` に共通化し、特許申請書類と共用する。
- 決裁欄は返さない。起案した審査官の氏名（`examiner`）は、問い合わせ先の確認に使うため返す。
- 画像ファイル名（`images`）は、XMLが参照しているものを返す方式に変えた。発送書類は全書類が
  1フォルダに入るため、フォルダ内の画像を数えると別の書類の画像が混ざる。特許申請書類にも適用する。
- 仕様書・DTDのうち、DTD（Ver1.0／1.1）とVer1.1の仕様書を `docs/xml_spec/` に戻した。Ver1.0の
  仕様書はgit履歴にある。

**実API疎通確認**：特願2016-182538で1回呼び出した。拒絶理由通知書（A131）2件と拒絶査定（A02）
1件が返り、一覧・本文とも警告なく読めた。
- XMLはZip直下にあり、Swaggerの図にある外側のフォルダは無い（1-8と同じ）。実装はどちらでも読める。
- 3件ともShift_JISのVer1.0。拒絶査定の起案日は2021-06-30で、移行期間中でもVer1.0の書類がある。

---

## 19. 特許拒絶理由通知書取得API（1-10）を対象外とする

**日付**：2026-12-25（ユーザー判断）

SPEC.mdでは `app_doc_cont_refusal_reason`（1-10）もPhase 3の対象としていたが、実装しない。
拒絶理由通知書は、特許発送書類取得API（1-9、18章）の `get_dispatched_documents` で取得できる。

---

## 7. 未解決（今後確認）

| # | 事項 | 状況 |
|---|---|---|
| 3 | 旧形式の国際出願番号・国際公開番号がAPIで通るか | Phase 1では関数と単体テストまで。1-14実装時（Phase 2以降）に確認 |
| 4 | 残回数がリセットされる時刻（JST 0時） | SPEC.mdの想定通りJST 0時として実装。実際の挙動は運用で確認 |
| 9 | `erasureIdentifier`の`"02"`〜`"15"`・`nationalPriorityLawCd`の実データでの値検証 | 15章でコード表は入手・実装済みだが、`"00"`／`"01"`以外は実データでの確認ができていない |
| 11 | 特許申請書類：画像を含む書類、10MB超のダウンロードURL、意見書・手続補正書以外の書類の実データ | 17章参照。合成データのテストのみで、実データでは未確認 |
| 13 | 特許発送書類：Ver1.1のXML、特許査定、補正の却下の決定、画像を含む書類の実データ | 18章参照。合成データのテストのみで、実データでは未確認 |
| 12 | コード表01640の審判書類（`C`で始まるコード） | `documentCode`マスタに未収録。特許向け（「特」欄に●）のコードはすべて収録済み。追加するかは未定 |
| 10 | `documentCode`マスタ（1,357件）の目視検証 | 16章参照。自動抽出のため全件の目視検証はできていない |

（解決済み：app_progress_simpleの`documentSeparator`／`documentCode`は6章の通り2026-12-09に実API疎通確認で確定。
cite_doc_infoの`patentDoc`／`nonPatentDoc`が配列であることも8章の通り2026-12-09に実API疎通確認で確定。
cite_doc_infoのコード表07010／07060／07070／07080（`citationType`／`documentType`／`issueCountryCd`／
`issueDateType`）も14章の通り2026-12-09に`docs/引用文献マスタコード表.pdf`の入手と実API疎通確認
（出願番号JP2016182538、特願2025-090552）で全項目確定。
`erasureIdentifier`（コード表05310）／`nationalPriorityLawCd`（コード表01290）のコード値の意味は
15章の通り2026-12-10にユーザー提供のマスタコード表PDFで確定。
`documentCode`（中間書類コード）マスタも16章の通り2026-12-10に
`docs/第Ⅲ章コード表(C0010-C1570).pdf`の入手で全1,357件確定）
