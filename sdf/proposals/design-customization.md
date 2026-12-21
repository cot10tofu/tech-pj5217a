# SDF デザイン調整機能の改修案

SDF の HTML 出力の見た目を、配布先のプロジェクトで手早く調整できるようにするための改修オプションです。どれも任意で、入れなくても今の SDF はそのまま動きます。各案は独立しているので、必要なものだけ選んで取り込めます。

## 1. いまある仕組み

改修の前提として、現時点で調整できる範囲をまとめます。

| 仕組み | 場所 | できること |
| --- | --- | --- |
| 色・フォントの CSS 変数 | `assets/theme.css` 冒頭の `--sdf-*` | 文字色、背景、アクセント、警告色、フォント、図の各部品の色を一括で変える |
| テーマの追加 CSS | `sdf.config.yaml` の `theme` | 自分の CSS を標準テーマの後に読み込み、変数やクラスを上書きする |
| 図とデザインの分離 | `references/svg-rules.md` | SVG は色を直接書かずクラスだけを使うので、テーマを変えても図を作り直さなくてよい |
| ブロック単位のテンプレート | フォーマット定義の `blocks.*.templates` | 受入条件など特定のブロックだけ HTML の出し方を差し替える |

たとえば次の CSS を `theme` に指定すると、アクセント色だけが変わります。

```css
:root {
  --sdf-accent: #8250df;
  --sdf-accent-soft: #fbefff;
}
```

## 2. 改修案の一覧

| 番号 | 改修案 | 効果 | 規模 | 優先度 |
| --- | --- | --- | --- | --- |
| A | 寸法と文字サイズの CSS 変数化 | レイアウトや文字の大きさを CSS 数行で変えられる | 小 | 高 |
| B | ダークモードでも上書きが効くようにする | 色を変えたのに暗い画面で元に戻る問題をなくす | 小 | 高 |
| C | テーマ見本ページを出すコマンド | テーマを直したときの崩れを一目で確かめられる | 中 | 高 |
| D | YAML で色や寸法を指定する欄 | CSS を書かずに調整できる | 小 | 中 |
| E | 外枠の HTML テンプレートの差し替え | ロゴ、ヘッダー、フッターを足せる | 中 | 中 |
| F | 印刷用の CSS | ブラウザの印刷や PDF 化がきれいになる | 小 | 中 |
| G | テーマの点検（未知の変数の警告） | 変数名の打ち間違いに気づける | 小 | 低 |

おすすめの順は A、B、C です。調整しやすさの大半はこの 3 つで決まり、D から G は必要になってからで十分です。

## 3. 各案の詳細

### A. 寸法と文字サイズの CSS 変数化

**いまの課題:** 色とフォントは変数ですが、寸法は `theme.css` に直書きです。本文の最大幅 1280px、目次の幅 260px、本文の文字サイズ 15px、行間 1.75、見出しの 28px・22px・19px・17px、本文の余白 32px 40px、スマホ表示に切り替わる幅 900px などがそうです。詰めた版や大きめの版を作るには、該当するクラスを一つずつ探して上書きする必要があります。

**改修内容:** `:root` に寸法の変数を足し、各クラスから参照させます。既定値は今の値と同じにするので、出力は変わりません。

```css
:root {
  --sdf-page-max: 1280px;
  --sdf-toc-width: 260px;
  --sdf-font-size: 15px;
  --sdf-line-height: 1.75;
  --sdf-h1: 28px;
  --sdf-h2: 22px;
  --sdf-h3: 19px;
  --sdf-h4: 17px;
  --sdf-doc-pad: 32px 40px 80px;
  --sdf-radius: 6px;
  --sdf-font-size-sm: 13px;
}
.sdf-layout { grid-template-columns: var(--sdf-toc-width) minmax(0, 1fr); max-width: var(--sdf-page-max); }
body { font-size: var(--sdf-font-size); line-height: var(--sdf-line-height); }
```

スマホ表示に切り替わる幅は、CSS 変数をメディアクエリの条件に使えないため変数にはできません。必要なら案 D の YAML 側で値を受け取り、生成時に埋め込みます。

**使う側の例（詰めた版）:**

```css
:root {
  --sdf-font-size: 14px;
  --sdf-line-height: 1.6;
  --sdf-page-max: 1100px;
  --sdf-toc-width: 220px;
}
```

**完了の目安:** 既定のままで生成した HTML が改修前と見た目で一致すること。上の 4 行だけで全体の詰まり具合が変わること。

### B. ダークモードでも上書きが効くようにする

**いまの課題:** 標準テーマは `@media (prefers-color-scheme: dark)` の中で `:root` の色を入れ直しています。利用者が `theme` で `:root { --sdf-accent: ... }` と書くと、明るい画面では効きますが、OS がダークモードだと標準テーマ側の暗い色の指定が残ります。結果として「色を変えたのにダークモードでは元の色に戻る」ように見えます。

**改修内容:** 次の 2 つを入れます。

1. `sdf.config.yaml` に `color_scheme` を足し、`auto`（今と同じ）、`light`（常に明るい色）、`dark`（常に暗い色）を選べるようにします。`light` と `dark` のときは `<html>` に `data-sdf-scheme` を付け、メディアクエリを使わずに色を決めます。
2. ダーク用の値を `[data-sdf-scheme="dark"]` でも定義し、上書きの書き方を README とリファレンスに明記します。

```css
/* 利用者がダークモードの色も変えたいとき */
:root { --sdf-accent: #8250df; }
@media (prefers-color-scheme: dark) {
  :root { --sdf-accent: #c297ff; }
}
```

**完了の目安:** `color_scheme: light` のとき、OS がダークモードでも明るい配色で表示されること。リファレンスに上の書き方の例があること。

### C. テーマ見本ページを出すコマンド

**いまの課題:** テーマを直したときに崩れていないかを確かめるには、実際の文書を生成して表、注記、図、コードなどを探して回る必要があります。

**改修内容:** 全種類の部品を 1 枚に並べた HTML を出すコマンドを足します。

```sh
python sdf.py styleguide --out build/styleguide.html
```

見本に含めるものは次のとおりです。

- 見出し h1 から h6 と、要件キーの表示
- 本文、箇条書き、番号付きリスト
- 表（見出し行あり、横に長いもの）
- 注記 3 種（通常、warning、danger）
- コードブロックとインラインコード
- 参照リンクと、切れた参照の表示
- SVG 図のすべてのクラス（node、start、decision、data、group、note、emph、muted と各ラベル）
- Mermaid の折りたたみ表示
- 色見本（`--sdf-*` の各変数を色の四角と値で並べる）

見本の元データはスキルの中に固定で持ち、利用者の文書には依存させません。プロジェクトの `theme` と案 D の指定は反映します。

**完了の目安:** 1 コマンドで見本 HTML が出て、`theme` を変えるとその変更が見本に反映されること。

### D. YAML で色や寸法を指定する欄

**いまの課題:** 色を 1 つ変えるだけでも CSS ファイルを用意する必要があります。

**改修内容:** `sdf.config.yaml` に `theme_tokens` を足し、書いた値を生成時に `--sdf-*` の変数へ変換して `theme` より前に差し込みます。

```yaml
theme_tokens:
  accent: "#8250df"
  accent-soft: "#fbefff"
  font-size: 14px
  page-max: 1100px
  dark:
    accent: "#c297ff"
```

- キーは `--sdf-` を除いた名前にします。`accent` は `--sdf-accent` になります。
- `dark:` の中は案 B のダーク用の値として出力します。
- 値は色、長さ、数値、フォント名だけを受け付け、`;`、`{`、`}`、`<` を含む値はエラーにします。CSS の差し込みを防ぐためです。
- 読み込み順は「標準テーマ → theme\_tokens → theme の CSS」です。細かい調整は CSS が最後に勝ちます。

**完了の目安:** 上の YAML だけで色と文字サイズが変わること。不正な値で分かりやすいエラーが出ること。

### E. 外枠の HTML テンプレートの差し替え

**いまの課題:** `assets/template.html` は固定で、ロゴ、社名入りのヘッダー、版管理の注記、独自のフッターを足すにはスキル本体を書き換えるしかありません。

**改修内容:** `sdf.config.yaml` に `html_template` を足し、プロジェクト内の HTML を枠として使えるようにします。

```yaml
html_template: theme/layout.html
```

- 差し込み位置は今と同じ `<!--SDF:title-->`、`<!--SDF:css-->`、`<!--SDF:toc-->`、`<!--SDF:body-->`、`<!--SDF:script-->` などをそのまま使います。
- `css`、`body`、`script` の 3 つが無いテンプレートはエラーにします。抜けると表示や Mermaid が壊れるためです。
- パスは `theme` と同じく、プロジェクト内のファイルに限ります。
- 置き場所をまとめやすいように、`theme/` フォルダに CSS とテンプレートを置く例を README に載せます。

**完了の目安:** ヘッダーにロゴを足したテンプレートで生成でき、必須の差し込み位置が抜けたテンプレートではエラーになること。

### F. 印刷用の CSS

**いまの課題:** 標準テーマに印刷用の指定がなく、ブラウザで印刷すると目次が左に残り、図や表がページの境目で切れます。

**改修内容:** `theme.css` に `@media print` を足します。

```css
@media print {
  .sdf-toc, .sdf-mermaid-render { display: none; }
  .sdf-layout { display: block; max-width: none; }
  .sdf-doc { padding: 0; }
  .sdf-figure, .sdf-table-wrap, .sdf-code, .sdf-note { break-inside: avoid; }
  .sdf-title { break-after: avoid; }
  a.sdf-ref { color: inherit; border-bottom: 0; }
}
```

印刷時は案 B に関係なく明るい配色を使います。

**完了の目安:** 印刷プレビューで目次が消え、図と表が途中で切れないこと。

### G. テーマの点検（未知の変数の警告）

**いまの課題:** `--sdf-acent` のように変数名を打ち間違えても、何も起きず気づけません。

**改修内容:** 既存の検証コマンドで `theme` の CSS と `theme_tokens` を読み、標準テーマに無い `--sdf-*` の名前があれば警告を出します。似た名前があれば候補も出します。

```text
warning theme.unknown_token: --sdf-acent は標準テーマにありません（候補: --sdf-accent）
```

**完了の目安:** 打ち間違えた変数名で警告が出て、正しい名前では出ないこと。

## 4. 取り込むときの注意

- **互換性:** どの案も既定値を今の値と同じにします。設定を足さなければ出力は変わりません。
- **Markdown 出力:** テーマは HTML 出力だけに効きます。Markdown 出力の見た目は変わりません。
- **図の色:** SVG はクラス名だけを使う決まりなので、どの案を入れても図を作り直す必要はありません。新しい色を図に足すときは、`svg-rules.md` のクラス一覧と `theme.css` の両方に追加します。
- **テスト:** 案ごとに「既定のまま生成した HTML が改修前と同じ」ことを確かめるテストを足すと、取り込み後の崩れに気づけます。
- **ドキュメント:** 新しい設定項目は `references/document-model.md` の設定表と、`config.py` の設定ひな形の両方に足します。

## 5. 設定ファイルの完成イメージ

A から F をすべて入れた場合の `sdf.config.yaml` の例です。

```yaml
sdf_version: 1
root: sdf.yaml
formats_dir: formats
output_dir: build
diagrams_dir: diagrams
color_scheme: auto          # auto / light / dark（案 B）
theme_tokens:               # 案 D
  accent: "#8250df"
  font-size: 14px
  dark:
    accent: "#c297ff"
theme: theme/custom.css     # 細かい調整（既存）
html_template: theme/layout.html   # 案 E
```
