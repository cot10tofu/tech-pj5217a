"""コマンドライン。init / new / validate / build / diagram pending / diagram commit / context"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import sys

from . import __version__, context as ctxmod, diagrams, inline, ir as irmod, model, render_html, render_md, yamlio
from .config import CONFIG_NAME, FORMAT_IDENT_RE, ConfigError, PathOutsideProject, Project, config_template, load_project
from .issues import Issues

EXIT_OK, EXIT_INVALID, EXIT_USAGE = 0, 1, 2
SCRIPT = "python3 " + os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sdf.py")


def _print(s: str = "", err: bool = False) -> None:
    stream = sys.stderr if err else sys.stdout
    stream.write(s + ("\n" if not s.endswith("\n") else ""))


# ---------------------------------------------------------------------------

def run_validation(project: Project) -> tuple[model.Document, list]:
    issues = Issues()
    doc = model.load_document(project, issues)
    infos = diagrams.validate_layer5(doc)
    return doc, infos


def report(issues: Issues, strict: bool, as_json: bool, extra: dict | None = None) -> None:
    items = issues.sorted()
    failed = issues.has_errors(strict)
    if as_json:
        out = {
            "ok": not failed,
            "strict": strict,
            "errors": len(issues.errors),
            "warnings": len(issues.warnings),
            "issues": [i.to_dict() for i in items],
        }
        if extra:
            out.update(extra)
        _print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    for i in items:
        _print(i.human())
    summary = f"エラー {len(issues.errors)} 件、警告 {len(issues.warnings)} 件"
    if strict and issues.warnings:
        summary += "（--strict のため警告もエラー扱い）"
    _print(("NG: " if failed else "OK: ") + summary)


def cmd_validate(args, project: Project) -> int:
    doc, _ = run_validation(project)
    report(doc.issues, args.strict, args.json)
    return EXIT_INVALID if doc.issues.has_errors(args.strict) else EXIT_OK


OUTPUT_KINDS = {"html": "html", "md": "md", "markdown": "md", "ir": "ir", "json": "ir"}


def cmd_build(args, project: Project) -> int:
    doc, infos = run_validation(project)
    if doc.issues.has_errors(args.strict):
        report(doc.issues, args.strict, args.json, {"built": []})
        if not args.json:
            _print("検証エラーがあるため出力しませんでした。validate のエラーを直してください。", err=True)
        return EXIT_INVALID
    kinds = [k.strip() for k in args.to.split(",") if k.strip()]
    unknown = [k for k in kinds if k not in OUTPUT_KINDS]
    if not kinds or unknown:
        _print(f"出力形式 {', '.join(unknown) or '(なし)'} はありません（html, md, ir）", err=True)
        return EXIT_USAGE
    base = args.name or doc.meta.get("id") or "document"
    if not re.fullmatch(r"[^/\\:]+", base) or base in (".", ".."):
        _print(f"出力ファイル名 {base} にはディレクトリを含められません", err=True)
        return EXIT_USAGE
    # --out は利用者がその場で指定する出力先なので、プロジェクトの外も許す。設定の output_dir は中だけ。
    out_dir = os.path.abspath(os.path.join(project.root_dir, args.out)) if args.out else project.abs(project.output_dir)
    ir = irmod.build_ir(doc, infos)
    outputs = []
    for k in dict.fromkeys(OUTPUT_KINDS[k] for k in kinds):
        if k == "html":
            outputs.append((base + ".html", render_html.render(ir, project)))
        elif k == "md":
            outputs.append((base + ".md", render_md.render(ir)))
        else:
            outputs.append((base + ".ir.json", json.dumps(ir, ensure_ascii=False, indent=2) + "\n"))
    # すべて一時ファイルに書いてから置き換え、途中で失敗しても新旧が混ざらないようにする
    os.makedirs(out_dir, exist_ok=True)
    tmps = []
    try:
        for name, text in outputs:
            tmp = os.path.join(out_dir, f".{name}.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(text)
            tmps.append((tmp, os.path.join(out_dir, name)))
    except OSError:
        for tmp, _ in tmps:
            if os.path.exists(tmp):
                os.remove(tmp)
        raise
    written = []
    for tmp, final in tmps:
        os.replace(tmp, final)
        written.append(os.path.relpath(final, project.root_dir).replace(os.sep, "/"))
    if args.json:
        report(doc.issues, args.strict, True, {"built": written})
    else:
        for i in doc.issues.sorted():
            _print(i.human())
        for w in written:
            _print(f"出力しました: {w}")
    return EXIT_OK


# ---------------------------------------------------------------------------

def _rules_text(project: Project) -> tuple[str, str | None]:
    with open(diagrams.rules_path(), encoding="utf-8") as fh:
        base = fh.read()
    ov = project.config.get("svg_rules_override")
    ov_text = None
    if ov:
        with open(project.abs(ov), encoding="utf-8") as fh:
            ov_text = fh.read()
    return base, ov_text


def cmd_diagram_pending(args, project: Project) -> int:
    doc, infos = run_validation(project)
    want = {"pending", "stale"} | ({"fallback"} if args.include_fallback else set())
    pend = [i for i in infos if i.state in want]
    if args.id:
        pend = [i for i in pend if i.id in args.id]
    rules, override = _rules_text(project)
    rows = []
    for i in pend:
        dtype, labels = diagrams.mermaid.extract_labels(i.block["source"])
        reason = {"pending": "SVG がまだない", "stale": "Mermaid ソースが変わった",
                  "fallback": "前回は変換をあきらめた（fallback）"}[i.state]
        if i.state == "pending" and i.lock and i.lock.get("source_hash") != i.hash:
            reason = "Mermaid ソースが変わった（前回は fallback）"
        rows.append({
            "id": i.id, "node": i.node.rel, "block": "blocks[%d]" % i.block["src_path"][1],
            "reason": reason, "state": i.state, "diagram_type": dtype, "labels": labels,
            "source": i.block["source"], "write_svg_to": i.staging_rel,
            "previous_svg": i.svg_rel if i.svg_exists else None,
            "commit": f"{SCRIPT} diagram commit '{i.id}'",
        })
    if args.json:
        _print(json.dumps({
            "count": len(rows),
            "rules": {"path": diagrams.rules_path(), "version": diagrams.rules_version(),
                      "override_path": project.config.get("svg_rules_override")},
            "rules_text": None if args.no_rules else rules,
            "override_text": None if args.no_rules else override,
            "diagrams": rows,
        }, ensure_ascii=False, indent=2))
        return EXIT_OK
    out = [f"# 作り直しが必要な図: {len(rows)} 件", ""]
    if not rows:
        _print("\n".join(out + ["作り直しが必要な図はありません。"]))
        return EXIT_OK
    out += [f"変換ルール: {diagrams.rules_path()}（version {diagrams.rules_version()}）", ""]
    out += ["手順: 各図について、ルールと自己チェックリストに従って SVG を書き、「書き出し先」に保存してから commit を実行する。", ""]
    for n, r in enumerate(rows, 1):
        out += [f"## {n}. {r['id']}", "",
                f"- ノード: `{r['node']}`（{r['block']}）",
                f"- 理由: {r['reason']}",
                f"- 図の種類: {r['diagram_type']}",
                f"- SVG の書き出し先: `{r['write_svg_to']}`"]
        if r["previous_svg"]:
            out.append(f"- 前回の SVG: `{r['previous_svg']}`（参考。上書きはしない）")
        if r["labels"] is not None:
            out.append("- SVG に必ず含めるラベル: " + "、".join(f"「{x}」" for x in r["labels"]))
        else:
            out.append("- ラベルの自動チェック対象外の図です。表示される文字をすべて入れてください")
        out.append(f"- 確定: `{r['commit']}`")
        out += ["", "```mermaid", diagrams.normalize_source(r["source"]).rstrip("\n"), "```", ""]
    if not args.no_rules:
        out += ["---", "", "# 変換ルール", "", rules.strip(), ""]
        if override:
            out += ["---", "", "# プロジェクトによる上書き（標準ルールより優先）", "", override.strip(), ""]
    _print("\n".join(out))
    return EXIT_OK


def cmd_diagram_commit(args, project: Project) -> int:
    doc, infos = run_validation(project)
    by_id = {i.id: i for i in infos}
    targets = []
    if args.all:
        targets = [i for i in infos if os.path.isfile(project.abs(i.staging_rel))]
        if args.fallback:
            _print("--fallback と --all は一緒に使えません", err=True)
            return EXIT_USAGE
    for did in args.id or []:
        if did not in by_id:
            _print(f"図 {did} が見つかりません（diagram pending で ID を確かめてください）", err=True)
            return EXIT_USAGE
        targets.append(by_id[did])
    if not targets:
        _print("確定する図がありません（ID を指定するか、--all で staging にある SVG をまとめて確定）", err=True)
        return EXIT_USAGE
    model_name = args.model or project.config.get("diagram_model")
    results = []
    failed = False
    for info in targets:
        res = {"id": info.id, "ok": False, "problems": []}
        if args.fallback:
            diagrams.write_lock(project, info, "fallback", model_name)
            res.update(ok=True, status="fallback")
            results.append(res)
            continue
        staging = project.abs(info.staging_rel)
        if not os.path.isfile(staging):
            if args.status == "reviewed" and info.state == "ok":
                diagrams.write_lock(project, info, "reviewed", info.lock.get("model") if info.lock else model_name)
                res.update(ok=True, status="reviewed")
            else:
                res["problems"].append({"severity": "error", "rule": "diagram.staging_missing",
                                        "message": f"SVG がありません: {info.staging_rel}"})
                failed = True
            results.append(res)
            continue
        try:
            with open(staging, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            res["problems"].append({"severity": "error", "rule": "svg.unreadable", "message": str(exc)})
            failed = True
            results.append(res)
            continue
        probs = diagrams.check_svg(text, info.block["source"])
        res["problems"] = [{"severity": s, "rule": r, "message": m} for s, r, m in probs]
        if any(s == "error" for s, _, _ in probs) or (args.strict and probs):
            failed = True
            results.append(res)
            continue
        os.makedirs(os.path.dirname(project.abs(info.svg_rel)), exist_ok=True)
        with open(project.abs(info.svg_rel), "w", encoding="utf-8") as fh:
            fh.write(diagrams.clean_svg(text))
        os.remove(staging)
        diagrams.write_lock(project, info, args.status, model_name)
        res.update(ok=True, status=args.status, svg=info.svg_rel, lock=info.lock_rel)
        results.append(res)
    if args.json:
        _print(json.dumps({"ok": not failed, "results": results}, ensure_ascii=False, indent=2))
    else:
        for r in results:
            head = f"{'確定しました' if r['ok'] else '確定できません'}: {r['id']}"
            if r.get("status"):
                head += f"（status: {r['status']}）"
            _print(head)
            for p in r["problems"]:
                label = "エラー" if p["severity"] == "error" else "警告"
                _print(f"  {label} [{p['rule']}] {p['message']}")
        if failed:
            _print("直せない場合は前回の SVG（なければ Mermaid ソース）が使われます。"
                   "あきらめる場合は --fallback で記録できます。", err=True)
    return EXIT_INVALID if failed else EXIT_OK


# ---------------------------------------------------------------------------

def cmd_context(args, project: Project) -> int:
    doc, _ = run_validation(project)
    if args.outline:
        _print(ctxmod.outline(doc, args.json))
        return EXIT_OK
    if not args.target:
        _print("キー（またはファイルパス）か --outline を指定してください", err=True)
        return EXIT_USAGE
    node = doc.find(args.target)
    if node is None:
        _print(f"{args.target} は見つかりません（context --outline で一覧を確かめてください）", err=True)
        return EXIT_USAGE
    if doc.issues.errors and not args.json:
        _print(f"<!-- 注意: 検証エラーが {len(doc.issues.errors)} 件あります。内容が不完全な可能性があります -->")
    _print(ctxmod.for_node(doc, node, depth=args.depth, full=args.full, as_json=args.json,
                            limit=max(args.limit, 0)))
    return EXIT_OK


# ---------------------------------------------------------------------------

def cmd_init(args) -> int:
    if args.format and not re.fullmatch(FORMAT_IDENT_RE, args.format):
        _print(f"--format は「名前/版」の形にしてください（例: requirements/v1）: {args.format}", err=True)
        return EXIT_USAGE
    root = os.path.abspath(args.dir)
    os.makedirs(root, exist_ok=True)
    cfg = os.path.join(root, CONFIG_NAME)
    if os.path.exists(cfg) and not args.force:
        _print(f"{CONFIG_NAME} は既にあります（上書きするなら --force）", err=True)
        return EXIT_USAGE
    with open(cfg, "w", encoding="utf-8") as fh:
        fh.write(config_template())
    manifest = os.path.join(root, "sdf.yaml")
    created = [CONFIG_NAME]
    if not os.path.exists(manifest) or args.force:
        doc = {"title": args.title}
        if args.format:
            doc["format"] = args.format
        if args.id:
            doc["id"] = args.id
        text = "# ルートマニフェスト（順番と階層だけを持つ）\n" + yamlio.dumps_plain({"document": doc, "children": []})
        with open(manifest, "w", encoding="utf-8") as fh:
            fh.write(text)
        created.append("sdf.yaml")
    for d in ("formats", "diagrams/staging"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    if args.format:
        fdir = os.path.join(root, "formats", args.format)
        if not os.path.exists(os.path.join(fdir, "format.yaml")):
            os.makedirs(fdir, exist_ok=True)
            name, _, ver = args.format.partition("/")
            with open(os.path.join(fdir, "format.yaml"), "w", encoding="utf-8") as fh:
                fh.write(f"# フォーマット定義（作り方は references/format-guide.md）\nname: {name}\nversion: {ver}\n"
                         "reference_keys: []\nblocks: {}\n")
            created.append(f"formats/{args.format}/format.yaml")
    gi = os.path.join(root, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8") as fh:
            fh.write("build/\ndiagrams/staging/\n")
        created.append(".gitignore")
    for c in created:
        _print(f"作成しました: {c}")
    return EXIT_OK


def _find_entry(project: Project, rel: str):
    """rel を登録しているマニフェストのエントリを探す。(manifest_rel, data, entry) を返す。"""
    todo = [project.root_manifest]
    seen = set()
    while todo:
        m = todo.pop(0)
        if m in seen or not os.path.isfile(project.abs(m)):
            continue
        seen.add(m)
        data = yamlio.load_rt(project.abs(m))
        stack = list(data.get("children") or [])
        while stack:
            e = stack.pop(0)
            f = model._norm_rel(m, str(e.get("file", "")))
            ch = e.get("children")
            if f == rel:
                return m, data, e
            if isinstance(ch, list):
                stack.extend(ch)
            elif isinstance(ch, str):
                sub = model._norm_rel(m, ch)
                if sub:
                    todo.append(sub)
    return None


def _parse_value(s: str):
    iss = Issues()
    v, _ = yamlio.load_text(s, "--set", iss)
    return s if v is None and iss.errors else v


def cmd_new(args, project: Project) -> int:
    from ruamel.yaml.comments import CommentedMap, CommentedSeq

    rel = posixpath.normpath(args.path.replace("\\", "/")).lstrip("./") if not args.path.startswith("../") else None
    if rel is None or rel.startswith(".."):
        _print("パスはプロジェクトのルートからの相対パスにしてください", err=True)
        return EXIT_USAGE
    sub_manifest = None
    if args.section:
        sub_manifest = posixpath.join(rel, "manifest.yaml")
        rel = posixpath.join(rel, "_section.yaml")
    elif not rel.endswith((".yaml", ".yml")):
        rel += ".yaml"
    doc = model.load_document(project, Issues())
    if rel in doc.by_rel or os.path.exists(project.abs(rel)):
        _print(f"{rel} は既にあります", err=True)
        return EXIT_USAGE
    if sub_manifest and os.path.exists(project.abs(sub_manifest)):
        _print(f"{sub_manifest} は既にあります", err=True)
        return EXIT_USAGE

    # 登録先を決める
    if args.parent:
        parent_rel = posixpath.normpath(args.parent)
        found = _find_entry(project, parent_rel)
        if not found:
            _print(f"親 {parent_rel} がマニフェストに見つかりません", err=True)
            return EXIT_USAGE
        m_rel, m_data, entry = found
        ch = entry.get("children")
        if isinstance(ch, str):
            m_rel = model._norm_rel(m_rel, ch)
            m_data = yamlio.load_rt(project.abs(m_rel))
            container = m_data["children"]
        else:
            if ch is None:
                entry["children"] = CommentedSeq()
            container = entry["children"]
    else:
        m_rel = args.manifest or project.root_manifest
        if not os.path.isfile(project.abs(m_rel)):
            _print(f"マニフェスト {m_rel} がありません", err=True)
            return EXIT_USAGE
        m_data = yamlio.load_rt(project.abs(m_rel))
        if m_data.get("children") is None:
            m_data["children"] = CommentedSeq()
        container = m_data["children"]

    base = posixpath.dirname(m_rel)
    new_entry = CommentedMap()
    new_entry["file"] = posixpath.relpath(rel, base or ".")
    if sub_manifest:
        new_entry["children"] = posixpath.relpath(sub_manifest, base or ".")
    pos = len(container)
    if args.after:
        after = posixpath.normpath(args.after)
        for idx, e in enumerate(container):
            if model._norm_rel(m_rel, str(e.get("file", ""))) == after:
                pos = idx + 1
                break
        else:
            _print(f"--after {after} が登録先に見つかりません", err=True)
            return EXIT_USAGE
    container.insert(pos, new_entry)

    # ノードファイルを作る
    node = {"title": args.title}
    if args.key:
        fields = doc.format.reference_fields if doc.format else []
        if not fields:
            _print("フォーマットに reference_keys がないため --key は使えません", err=True)
            return EXIT_USAGE
        prob = inline.key_problem(args.key)
        if prob:
            _print(f"参照キー {args.key!r} は使えません: {prob}", err=True)
            return EXIT_USAGE
        if args.key in doc.by_key:
            _print(f"参照キー {args.key} はすでに {doc.by_key[args.key].rel} で使われています", err=True)
            return EXIT_USAGE
        prop = ((doc.format.node_schema or {}).get("properties") or {}).get(fields[0]) or {}
        if isinstance(prop.get("pattern"), str) and not re.search(prop["pattern"], args.key):
            _print(f"警告: 参照キー {args.key} がフォーマットの形式（{prop['pattern']}）に合いません。validate でエラーになります",
                   err=True)
        node[fields[0]] = args.key
    for kv in args.set or []:
        if "=" not in kv:
            _print(f"--set は フィールド=値 の形で指定してください: {kv}", err=True)
            return EXIT_USAGE
        k, v = kv.split("=", 1)
        node[k.strip()] = _parse_value(v)
    node["blocks"] = []
    os.makedirs(os.path.dirname(project.abs(rel)), exist_ok=True)
    with open(project.abs(rel), "w", encoding="utf-8") as fh:
        fh.write(yamlio.dumps_plain(node))
    if sub_manifest:
        with open(project.abs(sub_manifest), "w", encoding="utf-8") as fh:
            fh.write("children: []\n")
    yamlio.dump_rt(m_data, project.abs(m_rel))
    _print(f"作成しました: {rel}")
    if sub_manifest:
        _print(f"作成しました: {sub_manifest}")
    _print(f"登録しました: {m_rel}")
    return EXIT_OK


# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sdf", description="SDF 構造化ドキュメントフレームワーク")
    p.add_argument("--version", action="version", version=f"sdf {__version__}")
    p.add_argument("-C", "--project", help="プロジェクトのディレクトリ（既定: カレントから上へ sdf.config.yaml を探す）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="設定ファイルとルートマニフェストを作る")
    s.add_argument("dir", nargs="?", default=".")
    s.add_argument("--title", required=True, help="文書のタイトル")
    s.add_argument("--format", help="フォーマット（例: requirements/v1）")
    s.add_argument("--id", help="文書ID（文書をまたぐ参照のために予約）")
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("new", help="ノードファイルを作り、マニフェストに登録する")
    s.add_argument("path", help="作るファイル（プロジェクトからの相対パス）。--section ならディレクトリ")
    s.add_argument("--title", required=True)
    s.add_argument("--parent", help="親ノードのファイル。その子として登録する")
    s.add_argument("--manifest", help="登録先のマニフェスト（既定: ルート）")
    s.add_argument("--after", help="このファイルの直後に登録する")
    s.add_argument("--section", action="store_true", help="章として _section.yaml とサブマニフェストを作る")
    s.add_argument("--key", help="参照キーの値（フォーマットの最初の reference_keys に入れる）")
    s.add_argument("--set", action="append", help="フィールド=値（値は YAML として解釈）")

    for name, h in (("validate", "5層の検証"), ("build", "HTML・Markdown・中間表現を出力")):
        s = sub.add_parser(name, help=h)
        s.add_argument("--json", action="store_true", help="AI 向けの JSON で出力")
        s.add_argument("--strict", action="store_true", help="警告もエラーとして扱う")
        if name == "build":
            s.add_argument("--to", default="html,md,ir", help="出力形式（html, md, ir をカンマ区切り）")
            s.add_argument("--out", help="出力先ディレクトリ（既定: 設定の output_dir）")
            s.add_argument("--name", help="出力ファイル名（既定: 文書ID か document）")

    d = sub.add_parser("diagram", help="図の SVG の作り直しと確定")
    dsub = d.add_subparsers(dest="dcmd", required=True)
    s = dsub.add_parser("pending", help="作り直しが必要な図と変換ルールを出す")
    s.add_argument("id", nargs="*", help="対象の図ID（キー#名前）")
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-rules", action="store_true", help="変換ルールの本文を含めない")
    s.add_argument("--include-fallback", action="store_true", help="fallback を記録した図も含める")
    s = dsub.add_parser("commit", help="SVG をチェックしてロックファイルに記録する")
    s.add_argument("id", nargs="*", help="図ID（キー#名前）")
    s.add_argument("--all", action="store_true", help="staging にある SVG をすべて確定する")
    s.add_argument("--model", help="SVG を書いたモデル名（ロックに記録）")
    s.add_argument("--status", choices=["auto", "reviewed"], default="auto")
    s.add_argument("--fallback", action="store_true", help="変換をあきらめ、Mermaid ソース表示として記録する")
    s.add_argument("--strict", action="store_true", help="警告があっても確定しない")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("context", help="AI に渡すまとまりを出す")
    s.add_argument("target", nargs="?", help="参照キー、またはノードのファイルパス")
    s.add_argument("--outline", action="store_true", help="章立てのツリーを出す")
    s.add_argument("--depth", type=int, default=1, help="参照先をたどる段数（既定 1）")
    s.add_argument("--full", action="store_true", help="参照先と逆参照も全文にする")
    s.add_argument("--limit", type=int, default=ctxmod.DEFAULT_LIMIT,
                   help=f"参照先・逆参照をそれぞれ何件まで含めるか（既定 {ctxmod.DEFAULT_LIMIT}、0 で無制限）")
    s.add_argument("--json", action="store_true", help="中間表現の形で出す")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd == "init":
            return cmd_init(args)
        project = load_project(args.project)
        if args.cmd == "validate":
            return cmd_validate(args, project)
        if args.cmd == "build":
            return cmd_build(args, project)
        if args.cmd == "diagram":
            return cmd_diagram_pending(args, project) if args.dcmd == "pending" else cmd_diagram_commit(args, project)
        if args.cmd == "context":
            return cmd_context(args, project)
        if args.cmd == "new":
            return cmd_new(args, project)
    except (ConfigError, PathOutsideProject) as exc:
        _print(str(exc), err=True)
        return EXIT_USAGE
    return EXIT_USAGE
