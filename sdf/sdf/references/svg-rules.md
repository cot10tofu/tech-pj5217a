---
version: 1.0
---
# SVG 変換ルール（第1版）

Mermaid のソースから SVG を直接書くときのルール。`diagram pending` がこのファイルを出力するので、
それを読んでから SVG を書き、最後の「自己チェックリスト」を確かめてから保存する。

> この版は設計仕様の項目に沿った最初の版。具体的な数値やクラス名は、代表的な図で試しながら後で詰める。
> スタイル部分（色・クラスの使い分け）はプロジェクトの `svg_rules_override` で上書きできる。上書きがあればそちらを優先する。

## 1. 出力形式

- ルート要素は `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 W H">`。`width`・`height` は書かない（HTML 側で幅に合わせて縮む）。
- `viewBox` は必ず付ける。原点は `0 0`、W と H は描いた内容に余白 16 を足した整数。
- ルートの最初の子に `<title>` を置き、図の内容を一言で書く（例: `<title>ログインの流れ</title>`）。
- 1ファイル1図。XML 宣言（`<?xml ...?>`）は付けても付けなくてもよい。DOCTYPE は書かない。
- 文字コードは UTF-8。インデントは2スペース。

## 2. 使える要素

`svg` `g` `defs` `marker` `symbol` `use` `title` `desc` `rect` `circle` `ellipse` `line` `polyline` `polygon` `path` `text` `tspan`

これ以外の要素は使わない（`style`、`image`、`a`、`foreignObject`、`script`、グラデーション、フィルタも使わない）。

`metadata` は書かない。ただしファイルの保存先が来歴情報（C2PA など）を `<metadata>` として書き足すことがあるため、`<metadata>` の中身は検査せず、HTML に埋め込むときに取り除く。

使える属性: 座標と形（`x` `y` `width` `height` `rx` `ry` `cx` `cy` `r` `x1` `y1` `x2` `y2` `d` `points` `transform` `dx` `dy`）、
`viewBox`、`id`、`class`、`text-anchor`、`dominant-baseline`、`marker-start` `marker-end`（値は `url(#id)` のみ）、
`markerWidth` `markerHeight` `refX` `refY` `orient` `markerUnits`、`href`（`#id` のみ）、`role`、`aria-*`、`data-*`。

## 3. スタイル

- 色・線・文字の見た目は **直接書かない**。`fill` `stroke` `stroke-width` `font-size` `font-family` `style` などは使わず、下のクラス名だけを使う。
  テーマ（CSS）を変えても SVG を作り直さずに済むようにするため。
- 1つの要素に複数のクラスを付けてよい（例: `class="sdf-label sdf-label-strong"`）。
- 一覧にないクラス名は使わない（validate が警告する）。

### クラス名一覧（第1版）

| クラス | 用途 |
| --- | --- |
| `sdf-bg` | 背景（通常は不要） |
| `sdf-node` | 標準のノード（処理・画面・参加者の箱） |
| `sdf-node-start` / `sdf-node-end` | 開始・終了（角丸の端点、状態図の開始・終了） |
| `sdf-node-decision` | 分岐（ひし形） |
| `sdf-node-data` | データ・外部システム（平行四辺形、円柱） |
| `sdf-node-actor` | 人・アクター |
| `sdf-node-group` | まとまり（subgraph、ボックス、alt/loop の枠） |
| `sdf-node-note` | 注記 |
| `sdf-node-emph` | 強調したいノード（エラーなど） |
| `sdf-node-muted` | 目立たせないノード |
| `sdf-label` | ノード内の文字（標準 14px） |
| `sdf-label-sm` | 小さい文字（12px、注記や補足） |
| `sdf-label-edge` | 線のラベル（12px） |
| `sdf-label-title` | 枠の見出し（太字） |
| `sdf-label-strong` | 太字（他のラベルクラスと組み合わせる） |
| `sdf-label-muted` | 薄い文字（他のラベルクラスと組み合わせる） |
| `sdf-edge` | 通常の線 |
| `sdf-edge-dashed` | 点線（`-.->`、非同期） |
| `sdf-edge-thick` | 太線（`==>`） |
| `sdf-edge-return` | 応答（シーケンス図の `-->>`） |
| `sdf-lifeline` | シーケンス図のライフライン |
| `sdf-activation` | シーケンス図の活性区間 |
| `sdf-arrowhead` | 塗りつぶしの矢じり（marker の中の path） |
| `sdf-arrowhead-open` | 開いた矢じり（marker の中の path） |
| `sdf-dot` | 点（状態図の開始点など） |

## 4. レイアウトの原則

- 流れの向き: Mermaid の指定に従う（`TD`/`TB` は上から下、`LR` は左から右）。シーケンス図は参加者を左から右、時間を上から下。
- 格子: 座標は 8 の倍数にそろえる。
- 間隔: 同じ段のノードの間は横 48 以上、段と段の間は縦 56 以上。シーケンス図のメッセージ間は縦 44 以上。
- 余白: 図全体の外周に 16。
- ノードの最小サイズ: 幅 96 × 高さ 40。ひし形は幅 120 × 高さ 64 以上。
- 同じ段のノードは高さをそろえ、中心線を合わせる。
- 分岐の「はい」は流れの向き（下・右）、「いいえ」は横に出す。

## 5. 文字の扱い

- 文字幅の目安: 全角 = フォントサイズ × 1.0、半角 = フォントサイズ × 0.6。
- 箱の幅 = 最も長い行の文字幅 + 左右の余裕 32（各 16）。高さ = 行数 × 20 + 上下の余裕 20。
- 文字は箱の中央に置く: `text-anchor="middle"`、`dominant-baseline="central"`、`x` と `y` は箱の中心。
- 1行の目安は全角 16 文字まで。超えるときや Mermaid に `<br>` があるときは `tspan` で折り返す（`x` を同じにし `dy="20"` で次の行）。
- Mermaid のラベルの文字は **一字一句そのまま** 入れる（省略・言い換え・要約をしない）。記号（`?` `（）` など）も残す。
- 文字の中の `&` `<` `>` は `&amp;` `&lt;` `&gt;` と書く。

## 6. 線の描き方

- 線は `path` で書き、曲げるときは直角（`H`・`V` コマンド）。斜め線は使わない（シーケンス図の自己メッセージも直角で戻す）。
- 線はノードを横切らない。避けられないときは外側を回る。
- 線の端はノードの辺の中点に付ける。矢じりの先端が辺にちょうど触れるようにする。
- 矢じりは `defs` の `marker` で1回だけ定義し、`marker-end="url(#arrow)"` で参照する。
  marker の中の path には `class="sdf-arrowhead"` を付ける。id は図の中で一意であればよい（HTML に埋め込むときに SDF が図ごとに付け替える）。
- 線のラベルは線の中点付近、線から 6 離して置く。必要なら `sdf-node-muted` の小さな背景箱を敷いてもよい。

## 7. 図の種類ごとの描き方

- **flowchart / graph**: `A[...]` は `rect`（`rx="6"`）、`A(...)` は角丸、`A([...])` は端点（`sdf-node-start`、`rx` を高さの半分）、
  `A{...}` はひし形（`polygon`、`sdf-node-decision`）、`A[(...)]` は円柱（`sdf-node-data`）、`A((...))` は円。
  `subgraph` は `sdf-node-group` の枠と、左上の `sdf-label-title`。ラベルのないノード（`A --> B` の `B`）は ID をそのまま文字にする。
- **sequenceDiagram**: 参加者は上端に箱（`sdf-node`、actor は `sdf-node-actor`）、そこから下へ `sdf-lifeline`。
  メッセージは水平の矢印と、その上のラベル（`sdf-label-edge`）。`-->>` は `sdf-edge-return`。
  `Note` は `sdf-node-note` の箱。`alt`/`loop`/`opt` は `sdf-node-group` の枠と左上の見出し（キーワード＋条件）。
- **stateDiagram**: 状態は角丸の箱、`[*]` の開始は `sdf-dot` の小円、終了は二重丸。遷移ラベルは線の横。
- **erDiagram / classDiagram**: エンティティ・クラスは見出し付きの箱。関係の線と、関係名のラベル。
- **その他の種類**: 上の原則に従い、Mermaid が表示するすべての文字を入れる（SDF のラベル自動チェックの対象外のことがある）。

## 8. 印

- ノードを表す要素（または箱と文字をまとめた `g`）に `data-node="ID"` を付ける。ID は Mermaid のノード ID（シーケンス図は参加者名）。
- 線を表す要素（または線とラベルの `g`）に `data-edge="始点ID->終点ID"` を付ける。
- 印は後で差分の確認やハイライトに使う。見た目には影響しない。

## 9. 禁止事項

- `script`、`foreignObject`、`style` 要素、`style` 属性、`on*` で始まるイベント属性。
- 外部参照: `href`・`xlink:href`・`url()` に `#id` 以外を書かない（`http:`、`data:`、`javascript:`、ファイル名など）。
- DOCTYPE、ENTITY、処理命令。
- 色・フォント・線幅の直書き（`fill="#..."` など）。
- 画像の埋め込み、フォントの埋め込み。

## 10. 自己チェックリスト（出力前に必ず確かめる）

1. ルートが `<svg xmlns="http://www.w3.org/2000/svg" viewBox="...">` で、最初の子が中身のある `<title>` か。
2. 使った要素・属性が 2 の一覧に入っているか。9 の禁止事項がないか。
3. Mermaid のラベル（ノード、線、枠、注記、参加者）が **すべて** 一字一句そのまま入っているか。`diagram pending` が示した「必ず含めるラベル」を1つずつ照合したか。
4. 色・線・文字の見た目をクラス名だけで指定したか。一覧にないクラスを使っていないか。
5. 文字が箱からはみ出していないか（5 の文字幅の目安で計算したか）。
6. 線がノードを横切っていないか。矢じりの向きと付く辺が正しいか。
7. すべてのノードに `data-node`、線に `data-edge` を付けたか。
8. `viewBox` の範囲に全体が収まり、外周に 16 の余白があるか。
9. 「書き出し先」の staging のパスに保存したか（確定済みの SVG を直接書き換えていないか）。
