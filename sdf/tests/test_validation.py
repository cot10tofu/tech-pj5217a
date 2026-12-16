"""5層の検証、インライン記法、展開、カスタムテンプレート。"""
import pytest

from conftest import rule_names, rules
from sdflib import formats, inline, yamlio
from sdflib.issues import Issues

INTRO = "overview/intro.yaml"


def node(r, body, path=INTRO):
    r.write(path, body)
    return r.json("validate")


@pytest.mark.parametrize("text,rule", [
    ("a: &x 1\nb: 2\n", "yaml.anchor"),
    ("a: &x 1\nb: *x\n", "yaml.alias"),
    ("a: !!int 1\n", "yaml.tag"),
    ("%TAG !e! tag:example.com,2000:\n---\na: 1\n", "yaml.tag_directive"),
    ("a: 1\n---\nb: 2\n", "yaml.multiple_documents"),
    ("a: [1\n", "yaml.syntax"),
    ("a: 1\na: 2\n", "yaml.duplicate_key"),
])
def test_yaml_restrictions(text, rule):
    iss = Issues()
    data, _ = yamlio.load_text(text, "x.yaml", iss)
    assert data is None and rule in {i.rule for i in iss.items}


def test_yaml_12_and_positions():
    iss = Issues()
    data, pos = yamlio.load_text("a: yes\nb:\n  - on\n  - 010\n", "x.yaml", iss)
    assert data == {"a": "yes", "b": ["on", 10]}   # YAML 1.2: yes/on は文字列
    assert pos[("b", 1)][0] == 4


def test_error_has_file_path_line(sample):
    res = node(sample, "title: x\nblocks:\n  - type: table\n    columns: [a, b]\n    rows:\n      - [1, 2]\n      - [1]\n")
    i = [i for i in res["issues"] if i["rule"] == "block.table_row_length"][0]
    assert (i["file"], i["path"], i["line"], i["layer"]) == (INTRO, "blocks[0].rows[1]", 7, 2)
    assert not res["ok"]


def test_human_output_format(sample):
    sample.write(INTRO, "title: x\nblocks:\n  - type: nope\n")
    p = sample("validate", check=1)
    assert "overview/intro.yaml:3:5: エラー [block.unknown_type] blocks[0].type:" in p.stdout
    assert "NG: エラー 1 件" in p.stdout


@pytest.mark.parametrize("body,rule", [
    ("blocks: []\n", "node.required"),
    ("title: x\nblocks:\n  - type: list\n    items: []\n", "block.minItems"),
    ("title: x\nblocks:\n  - type: text\n    body: a\n    extra: 1\n", "block.additionalProperties"),
    ("title: x\nblocks:\n  - type: diagram\n    source: 'graph TD'\n", "block.required"),
    ("title: x\nblocks:\n  - {type: text, body: a, name: n}\n  - {type: text, body: b, name: n}\n", "block.name_duplicate"),
    ("title: x\nblocks:\n  - {type: text, body: a, name: 'bad name'}\n", "block.pattern"),
])
def test_block_schema(sample, body, rule):
    assert rule in rule_names(node(sample, body))


def test_list_item_mapping_hint(sample):
    res = node(sample, "title: x\nblocks:\n  - type: list\n    items:\n      - 対象: 全員\n")
    assert any("引用符" in i["message"] for i in res["issues"])


@pytest.mark.parametrize("manifest,rule", [
    ("children:\n  - file: overview/intro.yaml\n  - file: overview/intro.yaml\n", "manifest.duplicate"),
    ("children:\n  - file: nothere.yaml\n", "manifest.file_missing"),
    ("children:\n  - file: ../outside.yaml\n", "manifest.path_invalid"),
    ("children:\n  - file: overview/*.yaml\n", "manifest.path_invalid"),
])
def test_manifest_errors(sample, manifest, rule):
    text = sample.read("sdf.yaml")
    head = text.split("children:")[0]
    sample.write("sdf.yaml", head + manifest)
    assert rule in rule_names(sample.json("validate"))


def test_manifest_cycle(sample):
    sample.write("functional/manifest.yaml", "children:\n  - file: auth/_section.yaml\n    children: manifest.yaml\n")
    assert "manifest.cycle" in rule_names(sample.json("validate"))


def test_format_field_errors(sample):
    text = sample.read("functional/loan/checkout.yaml")
    sample.write("functional/loan/checkout.yaml", text.replace("priority: should", "priority: maybe")
                 .replace("priority: must", "priority: maybe"))
    res = sample.json("validate")
    assert any(n.startswith("format.") or n.startswith("schema.") for n in rule_names(res))
    sample.write("functional/loan/checkout.yaml", text.replace("REQ-003", "XX-3"))
    assert any(n.startswith(("format.", "schema.", "ref.key_invalid")) for n in rule_names(sample.json("validate")))


def test_key_duplicate(sample):
    text = sample.read("functional/loan/checkout.yaml").replace("REQ-003", "REQ-001")
    sample.write("functional/loan/checkout.yaml", text)
    assert ("ref.key_duplicate", "functional/loan/checkout.yaml") in rules(sample.json("validate"))


def test_refs(sample):
    res = node(sample, "title: x\nblocks:\n  - type: text\n    body: '[[REQ-01]] [[REQ-001#nope]] [[DOC:REQ-1]] [[REQ-001'\n")
    names = rule_names(res)
    assert {"ref.broken", "ref.broken_local", "ref.cross_document", "inline.ref_unclosed"} <= names
    sev = {i["rule"]: i["severity"] for i in res["issues"]}
    assert sev["ref.cross_document"] == "warning" and sev["ref.broken"] == "error"


def test_ref_local_ok_and_path_hint(sample):
    res = node(sample, "title: x\nblocks:\n  - type: text\n    body: '[[REQ-001#flow|図]] [[REQ-001#ac]]'\n")
    assert res["ok"], res["issues"]
    res = node(sample, "title: x\nblocks:\n  - type: text\n    body: '[[functional/auth/login.yaml]]'\n")
    assert "参照キーを使って" in [i for i in res["issues"] if i["rule"] == "ref.broken"][0]["message"]


def test_unsafe_link(sample):
    res = node(sample, "title: x\nblocks:\n  - type: text\n    body: '[x](javascript:alert)'\n")
    assert "inline.unsafe_link" in rule_names(res)


def test_inline_parse():
    probs = []
    nodes = inline.parse("**太字** と `code` と [リンク](https://example.com) と [[REQ-1#a|ラベル]]\n次", probs)
    kinds = [n["t"] for n in nodes]
    assert {"strong", "code", "link", "ref", "br"} <= set(kinds)
    ref = [n for n in nodes if n["t"] == "ref"][0]
    assert (ref["key"], ref.get("local"), ref.get("label")) == ("REQ-1", "a", "ラベル")
    assert probs == []
    probs = []
    inline.parse("# 見出し", probs)
    assert [p.rule for p in probs] == ["inline.block_syntax"]
    assert inline.plain_text(inline.parse("**a** `b`")) == "a b"


def test_custom_block_errors(sample):
    text = sample.read("functional/auth/login.yaml")
    sample.write("functional/auth/login.yaml", text.replace("    criteria:\n", "    criteria_x:\n"))
    res = sample.json("validate")
    assert not res["ok"]
    assert any(i["file"] == "functional/auth/login.yaml" and i["path"].startswith("blocks[2]") for i in res["issues"])


def test_render_template():
    tpl = [{"type": "table", "caption": "受入 {{id}}", "rows": {"$each": "items", "$do": ["{{$number}}", "{{.}}"]}},
           {"$if": "note", "$then": {"type": "note", "body": "{{note}}"}, "$else": {"type": "text", "body": "なし"}}]
    out = formats.render_template(tpl, [{"id": "A", "items": ["x", "y"]}])
    assert out[0] == {"type": "table", "caption": "受入 A", "rows": [[1, "x"], [2, "y"]]}
    assert out[1] == {"type": "text", "body": "なし"}
    assert formats.render_template("<b>{{v}}</b>", [{"v": "<i>"}], escape=lambda s: s.replace("<", "&lt;")) == "<b>&lt;i></b>"


def test_custom_templates_used_in_build(sample):
    fmt = sample.read("formats/requirements/v1/format.yaml")
    fmt = fmt.replace("    expand: blocks/acceptance.expand.yaml\n",
                      "    expand: blocks/acceptance.expand.yaml\n    templates:\n"
                      "      html: blocks/acceptance.html\n      markdown: blocks/acceptance.md\n")
    sample.write("formats/requirements/v1/format.yaml", fmt)
    sample.write("formats/requirements/v1/blocks/acceptance.html", '<p class="ac">受入 {{id}} / {{remarks}}</p>')
    sample.write("formats/requirements/v1/blocks/acceptance.md", "**受入 {{id}}**: {{remarks}}\n")
    sample("build", check=0)
    html = sample.read("build/library-requirements.html")
    md = sample.read("build/library-requirements.md")
    assert '<p class="ac">受入 AC-1 / ロック中のログイン' in html
    assert "**受入 AC-1**: ロック中のログイン" in md
    assert "| No. | 前提 |" not in md  # 展開結果ではなくテンプレートで出す


def test_missing_template_file(sample):
    fmt = sample.read("formats/requirements/v1/format.yaml").replace(
        "    expand: blocks/acceptance.expand.yaml\n",
        "    expand: blocks/acceptance.expand.yaml\n    templates:\n      html: blocks/none.html\n")
    sample.write("formats/requirements/v1/format.yaml", fmt)
    assert "format.file_missing" in rule_names(sample.json("validate"))
