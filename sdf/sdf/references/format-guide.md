# フォーマットの作り方

フォーマットは、文書の章立て・項目・ID 体系・独自ブロックを決めるもの。SDF はその内容を知らない。
フォーマットはスキルではなく、各プロジェクトのリポジトリの `formats/<名前>/<版>/` に置く。

```
formats/requirements/v1/
├─ format.yaml                       定義（必須）
├─ node.schema.json                  ノードのフィールドの JSON Schema（任意）
└─ blocks/
    ├─ acceptance.schema.json        独自ブロックの JSON Schema
    ├─ acceptance.expand.yaml        基本ブロックへの展開ルール
    └─ acceptance.html               出力形式ごとのテンプレート（任意）
```

文書はルートマニフェストの `document.format: requirements/v1` で使うフォーマットを指定する。
`init --format requirements/v1` で `format.yaml` のひな形ができる。

## format.yaml

```yaml
name: requirements
version: v1
title: 要件定義フォーマット            # 任意
reference_keys:                       # 参照キーにするフィールド（任意、複数可）
  - field: req_id
node_schema: node.schema.json          # 任意。JSON（.json）か YAML で書く
display_fields:                        # 任意。HTML・Markdown でタイトルの下に表として出すフィールド
  - field: req_id
    label: 要件ID
  - field: depends_on
    label: 依存する要件
blocks:                                # 独自ブロック（任意）
  acceptance:
    schema: blocks/acceptance.schema.json
    expand: blocks/acceptance.expand.yaml
    templates:                         # 任意。特別な見た目が必要なときだけ
      html: blocks/acceptance.html
      markdown: blocks/acceptance.md
```

パスはすべて `format.yaml` のあるディレクトリからの相対パス。フォーマットのディレクトリの外を指すパス（`..` やシンボリックリンク）はエラー（`format.path_outside`）。

- `name`・`version` はディレクトリ名（`formats/<名前>/<版>/`）と一致させる。違うとエラー（`format.ident_mismatch`）。
  名前と版に使えるのは英数字・`_`・`-`・`.`（先頭に `.` は不可）。
- `reference_keys`・`display_fields` に同じフィールドを2回書くとエラー（`format.field_duplicate`）。

## 参照キー

`reference_keys` の `field` の値が参照キーになる。SDF はキーの形式や意味を知らないので、形式（例: `^REQ-[0-9]{3}$`）は
`node_schema` で決める。SDF が確かめるのは、文字列であること、使えない文字（`[ ] | # :` と空白）がないこと、全体で一意であること。
複数のフィールドを宣言すると、ノードはそれぞれの値で参照できる（アンカーには最初のキーを使う）。

## ノードのスキーマ（node_schema）

JSON Schema（draft-04/06/07 の範囲。検証には fastjsonschema を使う）。ノード全体（`title`・`blocks` を含む）に当てる。

```json
{
  "type": "object",
  "required": ["title", "req_id"],
  "properties": {
    "title": {"type": "string"},
    "blocks": {"type": "array"},
    "req_id": {"type": "string", "pattern": "^REQ-[0-9]{3}$"},
    "priority": {"enum": ["must", "should", "could"]},
    "depends_on": {"type": "array", "items": {"type": "string", "x-sdf-ref": true}}
  },
  "additionalProperties": false
}
```

- `"x-sdf-ref": true` を付けたフィールドは **参照型**。値（文字列、または文字列の配列）を参照キーとして検証し、
  リンク切れはエラーになる。`display_fields` に入れるとリンクとして表示され、逆参照にも数えられる。
  値の書き方はインラインの参照と同じ（`REQ-001`、`REQ-001#flow`）。
- 章ノード（`_section.yaml`）にもこのスキーマが当たる。章にキーを付けないなら `required` に入れない。

## 独自ブロック

### スキーマ

ブロックの `type` と `name` を除いた部分を検証する。

```json
{
  "type": "object",
  "required": ["criteria"],
  "properties": {
    "id": {"type": "string"},
    "criteria": {"type": "array", "minItems": 1, "items": {
      "type": "object", "required": ["given", "when", "then"],
      "properties": {"given": {"type": "string"}, "when": {"type": "string"}, "then": {"type": "string"}},
      "additionalProperties": false}},
    "remarks": {"type": "string"}
  },
  "additionalProperties": false
}
```

### 展開ルール

基本ブロックの配列を返すテンプレート（YAML）。

| 書き方 | 意味 |
| --- | --- |
| `"{{パス}}"` | 値で置き換える。パスはドット区切り（`a.b`）。`.` は現在の要素、`$index` は 0 始まり、`$number` は 1 始まりの番号 |
| 文字列全体が `{{パス}}` だけ | 値の型（数値・配列など）をそのまま使う |
| `{$each: パス, $do: テンプレート}` | 配列の各要素でテンプレートを評価した配列 |
| `{$if: パス, $then: …, $else: …}` | 値が空でなければ `$then`、空なら `$else`（省略時は何も出さない） |

リストの要素として書いた `$each`・`$if` の結果は、そのリストの中に展開して並べる。
内側の要素で見つからない名前は外側（ブロック本体）から探す。

```yaml
# blocks/acceptance.expand.yaml
- type: table
  caption: "受入条件 {{id}}"
  columns: ["No.", "前提", "操作", "期待結果"]
  rows:
    $each: criteria
    $do: ["{{$number}}", "{{given}}", "{{when}}", "{{then}}"]
- $if: remarks
  $then:
    type: note
    body: "{{remarks}}"
```

展開結果は基本ブロックのスキーマで検証される（`format.expand_invalid`）。展開後の文字列のインライン記法・参照も
通常どおり解釈される（例: `body: "関連: [[{{related}}]]"`）。

### 出力形式ごとのテンプレート（任意）

`templates.html`・`templates.markdown` を置くと、その出力形式では展開結果の代わりにテンプレートを使う。
テンプレートは文字列で、`{{パス}}` が置き換わる（HTML では値がエスケープされる）。`$each`・`$if` は使えない。
中間表現と、テンプレートのない出力形式では展開結果が使われる。

展開ルールとテンプレートの `{{パス}}` がブロックのスキーマの `properties` にない名前を指すと警告（`format.template_unknown_path`）。
打ち間違いで空欄のまま出力されるのを防ぐため。`.`・`$index`・`$number` と、`$each` の要素の中の名前はスキーマの `items` で確かめる。

## 版を上げるとき

互換性のない変更（必須フィールドの追加、キーの形式変更など）は新しい版（`v2`）のディレクトリを作り、
文書の `document.format` を書き換える。古い版は既存文書のために残す。
