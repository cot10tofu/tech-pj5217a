"""サンプル文書で全コマンドを通すテスト。"""
import json
import os

from conftest import rule_names, rules


def test_sample_validates_strict(sample):
    res = sample.json("validate", "--strict", check=0)
    assert res["ok"] and res["errors"] == 0 and res["warnings"] == 0


def test_build_outputs(sample):
    sample("build", check=0)
    html = sample.read("build/library-requirements.html")
    md = sample.read("build/library-requirements.md")
    ir = json.loads(sample.read("build/library-requirements.ir.json"))
    # HTML: 1ファイル完結、SVG 埋め込み、折りたたみの Mermaid ソースとボタン、SRI 付き CDN
    assert html.count("<svg") == 2
    assert '<details class="sdf-mermaid">' in html and "Mermaidで描画" in html
    assert "mermaid@13.0.0" in html and '"integrity": "sha384-' in html
    assert "<link" not in html and 'src="http' not in html  # 外部の CSS・スクリプトを読み込まない
    assert 'href="#REQ-001--flow"' in html
    assert "この項目を参照している箇所" in html
    # SVG の id は図ごとに付け替える
    assert 'id="d-REQ-001--flow-arrow"' in html and 'id="d-REQ-002--flow-arrow"' in html
    # Markdown: GFM、```mermaid、文書内アンカー
    assert "```mermaid\nflowchart TD" in md
    assert "[ログイン](#REQ-001)" in md and "[ログインの流れ図](#REQ-001--flow)" in md
    assert "| No. | 前提 | 操作 | 期待結果 |" in md
    assert "> [!WARNING]" in md
    # IR
    assert ir["sdf_ir_version"] == 1
    login = ir["nodes"][1]["children"][0]["children"][0]
    assert login["keys"] == ["REQ-001"]
    assert [r["key"] for r in login["referenced_by"]] == [None, "REQ-002", "REQ-003"]
    diag = login["blocks"][1]
    assert diag["type"] == "diagram" and diag["svg_status"] == "ok" and diag["svg"].startswith("<svg")
    acc = login["blocks"][2]
    assert acc["type"] == "table" and acc["origin"]["type"] == "acceptance"
    assert acc["rows"][0][0] == [{"t": "text", "v": "1"}]


def test_build_only_selected_formats(sample):
    sample("build", "--to", "md", "--out", "out2", check=0)
    assert sample.exists("out2/library-requirements.md")
    assert not sample.exists("out2/library-requirements.html")


def test_build_refuses_on_error(sample):
    sample.write("overview/intro.yaml", "title: x\nblocks:\n  - type: text\n    body: '[[REQ-999]]'\n")
    res = sample.json("build", check=1)
    assert not res["ok"] and res["built"] == []
    assert not sample.exists("build")


def test_strict_turns_warning_into_failure(sample):
    sample.write("stray.yaml", "title: 迷子\n")
    res = sample.json("validate", check=0)
    assert ("manifest.orphan", "stray.yaml") in rules(res)
    res = sample.json("validate", "--strict", check=1)
    assert not res["ok"]


def test_context_outline_and_node(sample):
    out = sample("context", "--outline", check=0).stdout
    assert "- [REQ-001] ログイン — `functional/auth/login.yaml`" in out
    out = sample("context", "REQ-002", check=0).stdout
    assert "- 対象: REQ-002 パスワードリセット" in out
    assert "- 上位の章: 認証" in out
    assert "- 参照先: REQ-001 ログイン" in out
    assert "[[REQ-001#flow|ログインの流れ図]]" in out          # 参照は記法のまま
    assert "```mermaid" in out and "<svg" not in out           # 図は Mermaid のみ
    assert "要点: 利用者は利用者番号とパスワードで" in out      # 参照先はタイトルと要点
    full = sample("context", "REQ-002", "--full", check=0).stdout
    assert "flowchart TD" in full                               # --full で参照先も全文
    j = json.loads(sample("context", "REQ-001", "--json", check=0).stdout)
    roles = [(i["role"], i["key"]) for i in j["included"]]
    assert ("target", "REQ-001") in roles and ("backref", "REQ-002") in roles
    # ファイルパスでも指定できる
    sample("context", "functional/auth/login.yaml", check=0)
    assert sample("context", "NOPE").returncode == 2


def test_context_depth(sample):
    j = json.loads(sample("context", "REQ-101", "--depth", "2", "--json", check=0).stdout)
    refs = {(i["key"], i["depth"]) for i in j["included"] if i["role"] == "reference"}
    assert refs == {("REQ-003", 1), ("REQ-001", 2)}
    j = json.loads(sample("context", "REQ-101", "--depth", "0", "--json", check=0).stdout)
    assert not [i for i in j["included"] if i["role"] == "reference"]


def test_init_and_new(empty, tmp_path):
    assert empty.exists("sdf.config.yaml") and empty.exists("sdf.yaml")
    empty("new", "spec", "--section", "--title", "仕様", check=0)
    empty("new", "spec/a.yaml", "--title", "A", "--parent", "spec/_section.yaml", check=0)
    empty("new", "spec/c", "--title", "C", "--parent", "spec/_section.yaml", check=0)
    empty("new", "spec/b.yaml", "--title", "B", "--parent", "spec/_section.yaml", "--after", "spec/a.yaml", check=0)
    empty("new", "intro.yaml", "--title", "はじめに", "--manifest", "sdf.yaml", check=0)
    assert empty.read("spec/manifest.yaml") == "children:\n  - file: a.yaml\n  - file: b.yaml\n  - file: c.yaml\n"
    out = empty("context", "--outline", check=0).stdout
    assert out.index("A —") < out.index("B —") < out.index("C —")
    empty.json("validate", "--strict", check=0)
    # 二重登録はできない
    assert empty("new", "intro.yaml", "--title", "x").returncode == 2
    # init の上書きは --force が必要
    from conftest import Runner
    assert Runner(tmp_path)("init", "p", "--title", "x").returncode == 2


def test_new_with_key_and_fields(sample):
    sample("new", "functional/loan/return.yaml", "--title", "返却", "--parent", "functional/_section.yaml",
           "--key", "REQ-004", "--set", "priority=must", "--set", "depends_on=[REQ-003]", check=0)
    text = sample.read("functional/loan/return.yaml")
    assert "req_id: REQ-004" in text and "priority: must" in text and "- REQ-003" in text
    assert "  - file: loan/return.yaml" in sample.read("functional/manifest.yaml")
    sample.json("validate", "--strict", check=0)
    j = json.loads(sample("context", "REQ-003", "--json", check=0).stdout)
    assert ("backref", "REQ-004") in [(i["role"], i["key"]) for i in j["included"]]


def test_missing_config(tmp_path):
    from conftest import Runner
    p = Runner(tmp_path)("validate")
    assert p.returncode == 2 and "sdf.config.yaml" in p.stderr
