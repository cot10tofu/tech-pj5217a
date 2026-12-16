"""図の pending・commit・stale・fallback と SVG チェック。"""
import json
import os
import re

import pytest

from conftest import rule_names
from sdflib import diagrams

SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'
OLD = "diagrams/REQ-001_flow.9f136e93.svg"
STAGED = "diagrams/staging/REQ-001_flow.9f136e93.svg"
EXTRA_NODE = ('  <g data-node="E"><rect class="sdf-node" x="304" y="200" width="112" height="40" rx="6"/>'
              '<text class="sdf-label" x="360" y="220">再入力</text></g>\n</svg>')


def change_source(r):
    text = r.read("functional/auth/login.yaml").replace("D --> A", "D --> E[再入力]")
    r.write("functional/auth/login.yaml", text)


def test_stale_then_commit(sample):
    change_source(sample)
    res = sample.json("validate", check=0)
    assert "diagram.stale" in rule_names(res)
    pend = json.loads(sample("diagram", "pending", "--json", check=0).stdout)
    d = pend["diagrams"][0]
    assert pend["count"] == 1 and d["id"] == "REQ-001#flow" and d["state"] == "stale"
    assert "再入力" in d["labels"] and d["write_svg_to"] == STAGED
    assert pend["rules_text"] and "version" in pend["rules"]
    # 前回の SVG をそのまま出すとラベル不足でエラー
    sample.write(STAGED, sample.read(OLD))
    res = sample.json("diagram", "commit", "REQ-001#flow", check=1)
    assert res["results"][0]["problems"][0]["rule"] == "svg.label_missing"
    assert sample.exists(STAGED)
    # 直すと確定でき、ロックのハッシュが変わる
    lock_before = sample.read(OLD.replace(".svg", ".lock.yaml"))
    sample.write(STAGED, sample.read(OLD).replace("</svg>", EXTRA_NODE))
    sample("diagram", "commit", "REQ-001#flow", "--model", "test-model", check=0)
    assert not sample.exists(STAGED)
    lock_after = sample.read(OLD.replace(".svg", ".lock.yaml"))
    assert lock_after != lock_before and "test-model" in lock_after
    sample.json("validate", "--strict", check=0)
    assert json.loads(sample("diagram", "pending", "--json", check=0).stdout)["count"] == 0


def test_pending_when_svg_missing(sample):
    for f in os.listdir(os.path.join(sample.cwd, "diagrams")):
        if f.startswith("REQ-002"):
            os.remove(os.path.join(sample.cwd, "diagrams", f))
    res = sample.json("validate", check=0)
    assert "diagram.pending" in rule_names(res)
    sample("build", "--to", "html", check=0)
    html = sample.read("build/library-requirements.html")
    assert html.count("<svg") == 1  # REQ-002 は Mermaid ソース表示に落ちる
    assert "sequenceDiagram" in html


def test_fallback(sample):
    change_source(sample)
    sample("diagram", "commit", "REQ-001#flow", "--fallback", check=0)
    res = sample.json("validate", check=0)
    assert "diagram.fallback" in rule_names(res) and "diagram.stale" not in rule_names(res)
    assert json.loads(sample("diagram", "pending", "--json", check=0).stdout)["count"] == 0
    pend = json.loads(sample("diagram", "pending", "--json", "--include-fallback", check=0).stdout)
    assert pend["count"] == 1
    sample("build", "--to", "html", check=0)
    assert sample.read("build/library-requirements.html").count("<svg") == 1


def test_commit_without_staging(sample):
    res = sample.json("diagram", "commit", "REQ-001#flow", check=1)
    assert res["results"][0]["problems"][0]["rule"] == "diagram.staging_missing"


def test_commit_strict_on_warning(sample):
    change_source(sample)
    svg = sample.read(OLD).replace("</svg>", EXTRA_NODE).replace('class="sdf-node"', 'class="my-box"', 1)
    sample.write(STAGED, svg)
    sample("diagram", "commit", "REQ-001#flow", "--strict", check=1)
    sample("diagram", "commit", "REQ-001#flow", check=0)


def test_orphan_diagram_file(sample):
    sample.write("diagrams/OLD_x.12345678.svg", "<svg/>")
    assert "diagram.orphan_file" in rule_names(sample.json("validate", check=0))


def good(body='<rect class="sdf-node" x="0" y="0" width="10" height="10"/>'):
    return f'<svg {SVG_NS} viewBox="0 0 10 10"><title>t</title>{body}</svg>'


@pytest.mark.parametrize("svg,rule", [
    ('<!DOCTYPE svg><svg/>', "svg.doctype"),
    ("<svg", "svg.parse"),
    ('<html/>', "svg.root"),
    (f'<svg {SVG_NS}><title>t</title></svg>', "svg.viewbox_missing"),
    (f'<svg {SVG_NS} viewBox="0 0 1 1"><rect/></svg>', "svg.title_missing"),
    (good("<script>alert(1)</script>"), "svg.element_forbidden"),
    (good("<foreignObject/>"), "svg.element_forbidden"),
    (good('<rect onclick="x()"/>'), "svg.event_attribute"),
    (good('<rect style="fill:red"/>'), "svg.style_attribute"),
    (good('<use href="https://example.com/a.svg#x"/>'), "svg.external_ref"),
    (good('<rect fill="url(https://e.com/x)"/>'), "svg.external_ref"),
    (good('<rect fill="red"/>'), "svg.inline_style"),
    (good('<rect class="unknown-class"/>'), "svg.class_unknown"),
])
def test_check_svg_rules(svg, rule):
    assert rule in {p[1] for p in diagrams.check_svg(svg, None)}


def test_check_svg_ok_and_labels():
    src = "flowchart LR\n  A[開始] --> B[終了]\n"
    ok = good('<g data-node="A"><text class="sdf-label">開始</text></g><g data-node="B"><text class="sdf-label">終 了</text></g>')
    assert diagrams.check_svg(ok, src) == []
    probs = diagrams.check_svg(good('<text class="sdf-label">開始</text>'), src)
    assert {p[1] for p in probs} == {"svg.label_missing", "svg.marks_missing"}


def test_embed_svg_prefixes_ids():
    svg = good('<defs><marker id="m"/></defs><path marker-end="url(#m)"/><use href="#m"/>')
    out = diagrams.embed_svg(svg, "p")
    assert 'id="p-m"' in out and "url(#p-m)" in out and 'href="#p-m"' in out and 'id="m"' not in out


def test_source_hash_ignores_trailing_space():
    assert diagrams.source_hash("graph TD\n A-->B  \n\n") == diagrams.source_hash("graph TD\n A-->B\n")
    assert re.fullmatch(r"REQ-001_flow\.[0-9a-f]{8}", diagrams.file_stem("REQ-001#flow"))


def test_metadata_is_ignored_and_stripped():
    meta = ('<metadata><c2pa:manifest xmlns:c2pa="http://c2pa.org/manifest">AAAA</c2pa:manifest>'
            '<script>x</script></metadata>')
    svg = good(meta)
    assert diagrams.check_svg(svg, None) == []
    out = diagrams.embed_svg(svg, "p")
    assert "metadata" not in out and "c2pa" not in out and "script" not in out
