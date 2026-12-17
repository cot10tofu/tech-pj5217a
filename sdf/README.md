# SDF（構造化ドキュメントフレームワーク）

YAML を正本とする構造化ドキュメントを、検証して HTML・Markdown・中間表現（JSON）に出力する仕組みです。
Claude Code のスキル `sdf/` として動きます。設計仕様は [docs/spec.md](docs/spec.md) にあります。

## 構成

```
docs/spec.md              設計仕様
sdf/                      Claude Code スキル（~/.claude/skills/sdf や .claude/skills/sdf に置く）
  SKILL.md                Claude が読む手順書
  references/             document-model.md / format-guide.md / svg-rules.md
  scripts/sdf.py          コマンドの入口
  scripts/sdflib/         本体（_vendor/ に ruamel.yaml と fastjsonschema を同梱）
  assets/                 theme.css / template.html
examples/requirements/    サンプル（フォーマット requirements/v1 と要件定義書）
tests/                    pytest
```

## 動かし方

Python 3.10 以上が必要です。依存はスキルに同梱しているので、インストールは要りません。

```
cd examples/requirements
python3 ../../sdf/scripts/sdf.py validate          # 5層の検証
python3 ../../sdf/scripts/sdf.py build             # build/ に .html .md .ir.json
python3 ../../sdf/scripts/sdf.py context REQ-002   # AI に渡すまとまり
python3 ../../sdf/scripts/sdf.py diagram pending   # SVG の作り直しが要る図
```

コマンドの一覧と作業の手順は `sdf/SKILL.md` にあります。

## テスト

```
python3 -m pytest tests
```

pytest だけが必要です（スキル自体は pytest を使いません）。

## 同梱しているライブラリ

| ライブラリ | 版 | ライセンス |
| --- | --- | --- |
| ruamel.yaml | 0.19.1 | MIT |
| fastjsonschema | 2.22.3 | BSD-3-Clause |

ライセンス文は `sdf/scripts/sdflib/_vendor/licenses/` にあります。
