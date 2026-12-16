# SDF ドキュメントモデル

マニフェスト、ノード、ブロック、インライン記法、参照、検証の仕様。

## プロジェクトの構成

```
プロジェクト/
├─ sdf.config.yaml        設定（init が作る）
├─ sdf.yaml               ルートマニフェスト
├─ formats/<名前>/<版>/   フォーマット（format-guide.md）
├─ diagrams/              確定済みの SVG とロックファイル
│   └─ staging/           AI が書いた未確定の SVG（commit で移動）
├─ build/                 build の出力（編集しない）
└─ …                      ノードファイル（配置は自由）
```

### sdf.config.yaml

| キー | 既定 | 内容 |
| --- | --- | --- |
| `sdf_version` | 1 | 必須 |
| `root` | `sdf.yaml` | ルートマニフェスト |
| `formats_dir` | `formats` | フォーマットの置き場所 |
| `output_dir` | `build` | build の出力先 |
| `diagrams_dir` | `diagrams` | SVG とロックファイルの置き場所 |
| `theme` | null | 追加の CSS（標準テーマの後に読み込む）。プロジェクト内のファイルに限る |
| `svg_rules_override` | null | SVG 変換ルールのスタイル上書き（Markdown）。`diagram pending` が標準ルールの後に出す。プロジェクト内のファイルに限る |
| `diagram_model` | null | `diagram commit` でロックに記録するモデル名の既定値 |
| `ignore` | [] | 孤立ファイル検出から外すパス（前方一致） |
| `mermaid_cdn` | mermaid@13.0.0（版固定・SRI 付き） | `{url, integrity}`。HTML の「Mermaidで描画」で読み込む mermaid.js。上書きするときは `integrity` に SRI のハッシュ（`sha256-`・`sha384-`・`sha512-` と base64）が必須で、ないと設定エラー（`config.mermaid_integrity`） |

パスはすべて設定ファイルからの相対パス。`..` でプロジェクトの外に出るパス、絶対パス、プロジェクトの外を指すシンボリックリンクは設定エラー（終了コード 2）になる。
設定エラーがあると validate・build などすべてのコマンドが止まる（出力もしない）。
マニフェストの `file`・`children` やフォーマットのファイルも同じで、シンボリックリンクはたどった先で判定する。

## マニフェスト

構造（順番と階層）だけを持つ。タイトルや中身はノードファイルに書く。

```yaml
# sdf.yaml（ルートマニフェスト）
document:
  title: システム要件定義書     # 必須
  format: requirements/v1       # 任意。formats/requirements/v1/format.yaml
  id: sysreq                    # 任意。文書をまたぐ参照のために予約
  lang: ja                      # 任意。HTML の lang（既定 ja）
  version: "1.2"                # 任意。HTML の副題に出る
children:
  - file: overview/intro.yaml
  - file: functional/_section.yaml
    children: functional/manifest.yaml   # サブマニフェストへのパス
  - file: appendix.yaml
    children:                            # その場で列挙してもよい
      - file: appendix/a.yaml
```

```yaml
# functional/manifest.yaml（サブマニフェスト）
children:
  - file: auth/login.yaml
```

- `file` と `children`（文字列）のパスは、**そのマニフェストのあるディレクトリからの相対パス**。
- 1つのファイルは1つのノード。ノードの内部識別はプロジェクトのルートからの相対パス（ファイルに ID は持たない）。
- 章も通常のノード（慣例で `_section.yaml`）。その下に子ノードやサブマニフェストをぶら下げる。
- ワイルドカードは使わない。ファイル分割の粒度はフォーマットが決める。
- ファイルがない、同じファイルが2か所に登録されている、マニフェストが循環している → エラー。
- どのマニフェストからも参照されない `.yaml` → 孤立ファイルとして警告（`formats/`、`diagrams/`、`build/` の中、`.` で始まるもの、`ignore` は除く。`formats/` などはディレクトリ単位で比べるので `formats-old/` は除かない）。

## ノード

```yaml
title: パスワードリセット      # 必須
req_id: REQ-002               # フォーマットのフィールド（任意の数）
blocks:                       # ブロックの配列
  - type: text
    body: 前提は [[REQ-001]] を参照。
```

`title` と `blocks` 以外のフィールドはフォーマットのもの。フォーマットのスキーマ（`node_schema`）で検証される。

## ブロック

すべてのブロックは `type` を持ち、任意で `name`（ローカル名。英数字・`_`・`-`、ノード内で一意）を持てる。
ローカル名があるブロックは `[[キー#ローカル名]]` で参照でき、HTML のアンカーになる。

| type | フィールド | 内容 |
| --- | --- | --- |
| `text` | `body`（インライン） | 段落。改行は改行として表示 |
| `list` | `items`、`ordered`（真偽値） | 箇条書き。要素は文字列か `{body, items}`（入れ子） |
| `table` | `columns`、`rows`、`caption` | 表。`rows` の各行は `columns` と同じ列数。セルは文字列・数値・真偽値・null |
| `diagram` | `name`（必須）、`source`（必須）、`lang`（`mermaid` のみ、既定）、`caption` | 図。正本は Mermaid |
| `code` | `body`、`lang`、`caption` | コード。インライン記法は解釈しない |
| `note` | `body`（インライン）、`level`（`info`/`warning`/`danger`、既定 info） | 注意書き・補足 |

フォーマットが登録した **独自ブロック**（例: `acceptance`）も書ける。独自ブロックはフォーマットのスキーマで検証され、
展開ルールで基本ブロックに変換されてからレンダラに渡る。独自ブロックの `name` は展開結果の最初のブロックに付く。

```yaml
blocks:
  - type: table
    caption: 貸出の上限
    columns: [区分, 冊数]
    rows:
      - [一般, 10]
  - type: list
    items:
      - 検索する
      - body: 予約する
        items: [窓口で受け取る]
  - type: diagram
    name: flow
    source: |
      flowchart TD
        A[開始] --> B[終了]
```

## インライン記法

`text`・`note` の `body`、`list` の要素、`table` の見出し・セル・キャプション、図とコードのキャプションで使える。

| 記法 | 意味 |
| --- | --- |
| `**太字**` | 太字（入れ子不可） |
| `` `コード` `` | インラインコード |
| `[表示](URL)` | リンク。URL は http・https・mailto・相対パス・`#アンカー` のみ（`//` や `\\` で始まるものは不可） |
| `[[キー]]` | 参照（表示は参照先のタイトル） |
| `[[キー\|表示]]` | 表示テキストを指定した参照 |
| `[[キー#ローカル名]]` | ブロック参照（表示は「タイトル#ローカル名」） |
| `[[文書ID:キー]]` | 文書をまたぐ参照（記法のみ予約。警告になり、リンクにならない） |
| `\` + 記号 | 記号をそのまま書く（例: `\*\*`、`\[\[`） |

見出し（`#`）・リスト（`-`）・引用（`>`）・コードブロック（```` ``` ````）は書けない。行頭に書くと警告になり、文字として表示される。

## 参照

- SDF は独自のノード ID を持たない。参照にはフォーマットが `reference_keys` で宣言したフィールドの値（参照キー）を使う。
- 参照キーは文字列で、全ノードで一意。`[` `]` `|` `#` `:` と空白は使えない。
- キーを持たないノードは参照できない（参照したいならフォーマットでキーを付ける）。
- 構造化参照: フォーマットのスキーマで `"x-sdf-ref": true` を付けたフィールドの値も参照として検証し、表示フィールドならリンクにする。
- アンカー: ノードは参照キー（なければパスから `n-…` を自動生成）、ブロックは `<ノードのアンカー>--<ローカル名>`。
  アンカーが重なる（例: キー `A--b` のノードと、キー `A` のノードのブロック `b`）とエラー（`ref.anchor_duplicate`）。
- 逆参照: build 時に全参照を集計し、各ノードの末尾に「この項目を参照している箇所」を出す（自分自身は除く）。

## 検証（validate）

5層で検証する。エラーがあれば build は出力しない。警告は止めないが、`--strict` でエラー扱いになる。

| 層 | 内容 | 主なルール |
| --- | --- | --- |
| 1. YAML構文 | YAML 1.2 として読めるか。アンカー・エイリアス・タグ禁止、1ファイル1文書、キー重複禁止 | `yaml.syntax` `yaml.anchor` `yaml.alias` `yaml.tag` `yaml.duplicate_key` `yaml.multiple_documents` |
| 2. SDF構造 | マニフェストとファイルの整合、ノードと基本ブロックの形、インライン記法 | `manifest.file_missing` `manifest.duplicate` `manifest.cycle` `manifest.orphan`（警告） `manifest.path_invalid` `node.*` `block.*` `inline.*` |
| 3. フォーマット | フォーマットの読み込み、ノードのフィールド、独自ブロックの形と展開結果 | `format.not_found` `format.path_outside` `format.ident_mismatch` `format.field_duplicate` `format.<スキーマのルール>` `format.expand_invalid` `format.template_unknown_path`（警告） |
| 4. 参照 | 参照キーの形・一意性、リンク切れ | `ref.key_duplicate` `ref.key_invalid` `ref.anchor_duplicate` `ref.broken` `ref.broken_local` `ref.cross_document`（警告） |
| 5. 図 | SVG の安全性、ラベルの存在、ハッシュの照合 | `svg.*` `diagram.lock_invalid` `diagram.pending`（警告） `diagram.stale`（警告） `diagram.fallback`（警告） |

スキーマ由来のルール名は `<接頭辞>.<JSON Schema のキーワード>`（例: `block.required`、`format.enum`）。
スキーマ検証は1つの対象につき最初の1件だけを報告する（ブロックは1つずつ検証するので、ブロックごとに1件）。

`--json` の出力:

```json
{
  "ok": false, "strict": false, "errors": 1, "warnings": 0,
  "issues": [
    {"severity": "error", "layer": 2, "rule": "block.table_row_length",
     "message": "列の数が見出し（2列）と合いません（1列）",
     "file": "functional/loan/checkout.yaml", "path": "blocks[1].rows[0]", "line": 10, "column": 9}
  ]
}
```

## 図とロックファイル

- 図の ID は `<参照キー>#<ローカル名>`（キーがなければ `<パス>#<ローカル名>`）。
- 確定済みの SVG は `diagrams/<ID を整えた名前>.<ハッシュ8桁>.svg`、ロックは同じ名前の `.lock.yaml`。

```yaml
diagram: REQ-012#flow
source_hash: sha256:…      # 正規化した Mermaid ソースの SHA-256
rules_version: "1.0"       # 変換ルールの版
model: …                   # SVG を書いたモデル（--model）
status: auto               # auto / reviewed / fallback
```

- 図の状態: SVG もロックもない・ハッシュ不一致で SVG がない → pending、ハッシュ不一致で前回の SVG がある → stale、fallback と記録 → fallback。
- 変換ルールの版が上がっても、Mermaid のソースが変わらない限り作り直しの対象にはならない。
- ロックの `diagram` が図の ID と違う、`status` が上の3つ以外、`source_hash` が `sha256:` と16進64桁でない → エラー（`diagram.lock_invalid`）。そのロックはないものとして扱う。
- `diagram commit` は SVG の `<metadata>` を取り除いてから確定し、ステージングのファイルを消す。

## 中間表現（IR）

`build --to ir` で `<出力先>/<文書ID>.ir.json` に出る。参照の解決と逆参照の付与まで済んだ JSON。

```json
{
  "sdf_ir_version": 1,
  "document": {"title": "...", "format": "requirements/v1", "id": "...", "lang": "ja"},
  "custom_templates": {},
  "nodes": [{
    "path": "functional/auth/login.yaml", "title": "ログイン", "keys": ["REQ-001"], "anchor": "REQ-001",
    "depth": 2, "fields": {"req_id": "REQ-001"}, "meta": [{"field": "req_id", "label": "要件ID", "value": [...]}],
    "blocks": [{"type": "text", "body": [{"t": "text", "v": "..."}, {"t": "ref", "key": "REQ-002", "display": "...",
               "target": {"path": "...", "key": "REQ-002", "anchor": "REQ-002", "title": "..."}, "resolved": true}]}],
    "referenced_by": [{"path": "...", "key": "...", "title": "...", "anchor": "..."}],
    "children": []
  }]
}
```

- インラインは `text` `br` `strong` `code` `link` `ref` のノード配列。
- 図ブロックは `source`（Mermaid）、`svg`（確定済み SVG、なければ null）、`svg_status`（ok / stale / pending / fallback）、`diagram_id` を持つ。
- 独自ブロックから展開されたブロックは `origin: {type, index, part, count, data}` を持つ（`data` は最初のブロックだけ）。
- 新しい出力形式は、この IR を読むレンダラを足すだけで作れる。
