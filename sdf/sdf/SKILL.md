---
name: sdf
description: YAML を正本とする構造化ドキュメント（要件定義書・基本設計書など）を SDF で書く・直す・検証する・HTML/Markdown に出力するときに使う。プロジェクトに sdf.config.yaml や sdf.yaml（ルートマニフェスト）があるとき、または SDF で新しく文書を作りたいときに読む。
---

# SDF（構造化ドキュメントフレームワーク）

SDF は、YAML で書いた文書を検証し、HTML・Markdown・中間表現（JSON）に変換する仕組み。
文書の章立て・項目・ID体系はプロジェクトの「フォーマット」が決め、SDF はその中身を知らない。

判断が要る作業（執筆・修正・検証エラーの修正・図の SVG 化）は Claude が行い、
毎回同じ結果が要る作業（検証・ビルド・ハッシュ記録・安全性チェック・context 出力）は同梱スクリプトが行う。
スクリプトは AI を呼ばない。

## コマンド

スクリプトはこのスキルのディレクトリにある `scripts/sdf.py`。以下では `SDF` と書く:

```
SDF="python3 <このスキルのディレクトリ>/scripts/sdf.py"
```

カレントディレクトリから上へ `sdf.config.yaml` を探す。別の場所なら `-C <ディレクトリ>` を付ける。
Python 3.10 以上が必要。依存（ruamel.yaml, fastjsonschema）は同梱しているので pip は不要。

| コマンド | 内容 |
| --- | --- |
| `$SDF init [DIR] --title T [--format 名前/版]` | 設定ファイルとルートマニフェストを作る |
| `$SDF new PATH --title T [--parent FILE] [--after FILE] [--section] [--key K] [--set f=v]` | ノードを作りマニフェストに登録する |
| `$SDF validate [--json] [--strict]` | 5層の検証 |
| `$SDF build [--to html,md,ir] [--strict] [--out DIR] [--name N]` | 出力（検証エラーがあれば出力しない。知らない形式はどれも出さずに終了コード 2） |
| `$SDF diagram pending [--json] [--no-rules]` | 作り直しが必要な図と変換ルールを出す |
| `$SDF diagram commit ID... / --all [--model M]` | SVG をチェックしてロックファイルに記録する |
| `$SDF context --outline` / `$SDF context KEY [--depth N] [--full] [--limit N] [--json]` | 作業に必要な部分だけを出す（逆参照は既定で20件まで。`--limit 0` で全件） |

終了コード: 0 = 成功、1 = 検証エラー（`--strict` なら警告も）、2 = 使い方の誤り・設定がない。

## 作業の手順（必ず守る）

1. **まず地図を見る。** `$SDF context --outline` で章立てを確かめる。全ファイルを読まない。
2. **対象だけを読む。** 直すノードは `$SDF context <キー>` で、本文・上位の章・参照先・逆参照をまとめて読む。
   ファイルを直接開くのは編集するときだけ。
3. **ノードを足すときは `new` を使う。** マニフェストへの登録漏れ（孤立ファイル）を防ぐ。章は `--section`。
4. **編集する。** 書き方は `references/document-model.md`。フォーマット固有のフィールドと独自ブロックは
   プロジェクトの `formats/<名前>/<版>/` を見る。
5. **変更したら必ず `$SDF validate --json` を実行し、エラーが 0 件になるまで直す。** CI はないので、これが唯一の検証。
   出力の `file`・`line`・`path`（例: `blocks[2].rows[1]`）・`rule` で場所と原因がわかる。警告も、理由がなければ直す。
6. **図を足した・変えたら** 下の「図の手順」を行う。
7. 出力が必要なら `$SDF build`。

## 図の手順

図の正本は Mermaid のソース（`diagram` ブロック）。SVG は Claude が変換ルールに従って直接書く。
外部の描画ツールは使わない。Mermaid のソースが変わらない限り作り直さない。

1. `$SDF diagram pending` を実行する。作り直しが必要な図、必ず含めるラベル、SVG の書き出し先（`diagrams/staging/…svg`）、
   変換ルール（`references/svg-rules.md`）が出る。
2. 図ごとに、変換ルールを守って SVG を書き、ルール末尾の **自己チェックリスト** を確かめてから、書き出し先に保存する。
   確定済みの `diagrams/*.svg` を直接書き換えない。
3. `$SDF diagram commit --all --model <SVG を書いたモデル名>` を実行する。安全性（禁止要素・外部参照）とラベルの存在を
   チェックし、通れば確定して `diagrams/<名前>.lock.yaml` にハッシュを記録する。
4. エラーが出たら SVG を直して 3 をやり直す。どうしても変換できない図は
   `$SDF diagram commit <ID> --fallback` で記録する（HTML では Mermaid のソースを表示する）。

SVG がない図・古い図は警告になる（エラーではない）。build は前回確定した SVG、なければ Mermaid のソースを使う。
人の確認は図ごとには行わない。文書の変更をレビューするときに、変更された図を目視してもらう。

## 守ること

- YAML のアンカー（`&`）、エイリアス（`*`）、タグ（`!`）は使わない（検証エラーになる）。
- 本文（`body` など）に書けるのは **太字**・`コード`・[リンク](URL)・`[[キー]]` 参照だけ。見出しやリストは書けない。
  箇条書きは `list` ブロック、注意書きは `note` ブロックを使う。
- 参照は参照キーで書く（`[[REQ-001]]`、`[[REQ-001|表示]]`、`[[REQ-001#ローカル名]]`）。ファイルパスでは参照できない。
  `[[文書ID:キー]]` は予約のみで、まだ解決されない。
- 値に `: ` を含む文字列は引用符で囲む（YAML がキーと値として読んでしまう）。
- マニフェストにワイルドカードは使えない。子ノードはすべて列挙する。
- 生成物（`build/`、`diagrams/staging/`）は編集しない。

## 参考資料

- `references/document-model.md` — マニフェスト、ノード、ブロック、インライン記法、参照、検証ルールの一覧
- `references/format-guide.md` — フォーマット（スキーマ、参照キー、独自ブロックと展開ルール）の作り方
- `references/svg-rules.md` — SVG 変換ルールとクラス名一覧（バージョン付き）
- `assets/theme.css` — 標準テーマ（SVG のクラス定義を含む）、`assets/template.html` — HTML の枠
