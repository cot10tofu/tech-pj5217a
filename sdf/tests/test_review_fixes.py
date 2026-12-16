"""PR #1 のレビューで指摘された点の回帰テスト。"""
import json
import os
import re

from conftest import Runner, rule_names

OLD = "diagrams/REQ-001_flow.9f136e93.svg"
LOCK = "diagrams/REQ-001_flow.9f136e93.lock.yaml"
FMT = "formats/requirements/v1/format.yaml"


def set_theme(r, value):
    cfg = re.sub(r"^theme:.*$", f"theme: {value}", r.read("sdf.config.yaml"), flags=re.M)
    r.write("sdf.config.yaml", cfg)


# --- プロジェクトの外を指すパス -------------------------------------------------

def test_theme_outside_project(sample, tmp_path):
    (tmp_path / "secret.css").write_text("body{} </STYLE><script>x</script>", encoding="utf-8")
    set_theme(sample, "../secret.css")
    p = sample("build")
    assert p.returncode == 2 and "theme" in p.stderr
    assert not sample.exists("build")


def test_theme_symlink_outside(sample, tmp_path):
    (tmp_path / "secret.css").write_text("body{}", encoding="utf-8")
    os.symlink(tmp_path / "secret.css", os.path.join(sample.cwd, "theme.css"))
    set_theme(sample, "theme.css")
    assert sample("build").returncode == 2


def test_theme_cannot_close_style(sample):
    sample.write("theme.css", "a{} </STYLE><script>x</script>")
    set_theme(sample, "theme.css")
    sample("build", "--to", "html", check=0)
    html = sample.read("build/library-requirements.html")
    assert "</STYLE><script>" not in html and "<\\/STYLE>" in html


def test_template_outside_format_dir(sample, tmp_path):
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    fmt = sample.read(FMT).replace("    expand: blocks/acceptance.expand.yaml\n",
                                   "    expand: blocks/acceptance.expand.yaml\n    templates:\n"
                                   "      html: ../../../../secret.txt\n")
    sample.write(FMT, fmt)
    res = sample.json("build", check=1)
    assert "format.path_outside" in rule_names(res)


def test_format_ident_outside(sample):
    sample.write("sdf.yaml", sample.read("sdf.yaml").replace("format: requirements/v1", "format: ../x/y"))
    assert sample("validate").returncode == 1


def test_manifest_symlink_outside(sample, tmp_path):
    (tmp_path / "out.yaml").write_text("title: 外\n", encoding="utf-8")
    os.symlink(tmp_path / "out.yaml", os.path.join(sample.cwd, "overview", "link.yaml"))
    sample.write("sdf.yaml", sample.read("sdf.yaml").replace(
        "  - file: overview/intro.yaml\n", "  - file: overview/intro.yaml\n  - file: overview/link.yaml\n"))
    res = sample.json("validate", check=1)
    assert "manifest.path_invalid" in rule_names(res)


def test_init_format_and_build_name(tmp_path, sample):
    r = Runner(tmp_path)
    assert r("init", "p", "--title", "x", "--format", "../../evil").returncode == 2
    assert not (tmp_path / "evil").exists() and not (tmp_path / "p").exists()
    assert sample("build", "--name", "../evil").returncode == 2
    assert not os.path.exists(os.path.join(os.path.dirname(sample.cwd), "evil.html"))


# --- アンカーの衝突 ---------------------------------------------------------------

def test_anchor_collision(empty):
    empty("new", "x/y.yaml", "--title", "XY", check=0)
    empty("new", "x-y.yaml", "--title", "X-Y", check=0)
    res = empty.json("validate", check=1)
    i = [i for i in res["issues"] if i["rule"] == "ref.anchor_duplicate"]
    assert len(i) == 1 and i[0]["file"] == "x-y.yaml" and "n-x-y" in i[0]["message"]


def test_block_anchor_collision(sample):
    # ノード REQ-001 のブロック flow のアンカーは REQ-001--flow。同じ値の参照キーとぶつける
    text = sample.read("functional/loan/checkout.yaml").replace("REQ-003", "REQ-001--flow")
    sample.write("functional/loan/checkout.yaml", text)
    assert "ref.anchor_duplicate" in rule_names(sample.json("validate"))


# --- build の部分出力 -------------------------------------------------------------

def test_build_unknown_kind_writes_nothing(sample):
    p = sample("build", "--to", "html,bogus")
    assert p.returncode == 2 and "bogus" in p.stderr
    assert not sample.exists("build/library-requirements.html")


def test_build_replaces_all(sample):
    sample("build", check=0)
    assert not [f for f in os.listdir(os.path.join(sample.cwd, "build")) if f.endswith(".tmp")]


# --- context の上限 ---------------------------------------------------------------

def test_context_limit(sample):
    j = json.loads(sample("context", "REQ-001", "--json", "--limit", "1", check=0).stdout)
    assert [i["role"] for i in j["included"]].count("backref") == 1
    assert j["omitted"]["backref"] >= 1
    out = sample("context", "REQ-001", "--limit", "1", check=0).stdout
    assert "逆参照: 他" in out
    j = json.loads(sample("context", "REQ-001", "--json", "--limit", "0", check=0).stdout)
    assert j["omitted"] == {"reference": 0, "backref": 0}


# --- フォーマット -----------------------------------------------------------------

def test_template_typo_warning(sample):
    p = "formats/requirements/v1/blocks/acceptance.expand.yaml"
    sample.write(p, sample.read(p).replace("{{id}}", "{{idd}}").replace("{{given}}", "{{gven}}"))
    res = sample.json("validate", check=0)
    w = [i for i in res["issues"] if i["rule"] == "format.template_unknown_path"]
    assert len(w) == 1 and "{{idd}}" in w[0]["message"] and "{{gven}}" in w[0]["message"]


def test_reference_keys_duplicate(sample):
    sample.write(FMT, sample.read(FMT).replace("  - field: req_id\nnode_schema", "  - field: req_id\n  - field: req_id\nnode_schema"))
    res = sample.json("validate", check=1)
    assert "format.field_duplicate" in rule_names(res) and "ref.key_duplicate" not in rule_names(res)


def test_format_name_mismatch(sample):
    sample.write(FMT, sample.read(FMT).replace("version: v1", "version: v2"))
    assert "format.ident_mismatch" in rule_names(sample.json("validate", check=1))


# --- ロックファイル ----------------------------------------------------------------

def test_lock_invalid(sample):
    lock = sample.read(LOCK)
    sample.write(LOCK, lock.replace("status: auto", "status: bogus"))
    assert "diagram.lock_invalid" in rule_names(sample.json("validate", check=1))
    sample.write(LOCK, lock.replace("diagram: REQ-001#flow", "diagram: REQ-002#flow"))
    assert "diagram.lock_invalid" in rule_names(sample.json("validate", check=1))
    sample.write(LOCK, lock.replace("sha256:", "md5:"))
    assert "diagram.lock_invalid" in rule_names(sample.json("validate", check=1))


# --- リンク・孤立ファイル・new -------------------------------------------------------

def test_protocol_relative_link(sample):
    sample.write("overview/intro.yaml", "title: x\nblocks:\n  - type: text\n    body: '[x](//evil.example/phish)'\n")
    assert "inline.unsafe_link" in rule_names(sample.json("validate", check=1))


def test_orphan_in_similar_dir(sample):
    sample.write("formats-old/stray.yaml", "title: x\n")
    res = sample.json("validate", check=0)
    assert any(i["rule"] == "manifest.orphan" and i["file"] == "formats-old/stray.yaml" for i in res["issues"])


def test_new_duplicate_key(sample):
    p = sample("new", "functional/dup.yaml", "--title", "重複", "--parent", "functional/_section.yaml", "--key", "REQ-001")
    assert p.returncode == 2 and "REQ-001" in p.stderr
    assert not sample.exists("functional/dup.yaml")
    p = sample("new", "functional/odd.yaml", "--title", "形式違い", "--parent", "functional/_section.yaml", "--key", "X-1")
    assert p.returncode == 0 and "警告" in p.stderr


# --- SVG の metadata ----------------------------------------------------------------

META = '<metadata><script>alert(1)</script></metadata></svg>'


def test_ir_and_commit_strip_metadata(sample):
    sample.write(OLD, sample.read(OLD).replace("</svg>", META))
    sample("build", "--to", "ir", check=0)
    ir = sample.read("build/library-requirements.ir.json")
    assert "<svg" in ir and "metadata" not in ir and "alert" not in ir
    # commit で保存する SVG からも取り除く
    sample.write("diagrams/staging/REQ-001_flow.9f136e93.svg", sample.read(OLD))
    sample("diagram", "commit", "REQ-001#flow", check=0)
    assert "metadata" not in sample.read(OLD)
