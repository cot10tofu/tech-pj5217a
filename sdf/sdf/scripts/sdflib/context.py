"""context コマンド: AI に渡すまとまりを少ないトークンで出す。"""
from __future__ import annotations

import json
import re

from . import inline, ir as irmod, render_md
from .model import Document, Node

SUMMARY_CHARS = 160


def outline(doc: Document, as_json: bool = False) -> str:
    def node_obj(n: Node) -> dict:
        return {"title": n.title, "keys": n.keys, "path": n.rel, "children": [node_obj(c) for c in n.children]}

    if as_json:
        return json.dumps({"document": {"title": doc.meta.get("title"), "format": doc.meta.get("format")},
                           "outline": [node_obj(n) for n in doc.roots]}, ensure_ascii=False, indent=2)
    lines = [f"# {doc.meta.get('title', '')}" + (f"（format: {doc.meta['format']}）" if doc.meta.get("format") else ""),
             "", f"ルートマニフェスト: {doc.project.root_manifest}", ""]

    def walk(ns, depth):
        for n in ns:
            key = f"[{', '.join(n.keys)}] " if n.keys else ""
            lines.append("  " * depth + f"- {key}{n.title} — `{n.rel}`")
            walk(n.children, depth + 1)

    walk(doc.roots, 0)
    return "\n".join(lines) + "\n"


def _summary(node: Node) -> str:
    for b in node.blocks:
        if b["type"] in ("text", "note"):
            t = inline.plain_text(b["body"]).replace("\n", " ").strip()
            if t:
                return t if len(t) <= SUMMARY_CHARS else t[:SUMMARY_CHARS] + "…"
    return ""


def _refs_of(node: Node, doc: Document) -> list[Node]:
    out = []
    for r in node.refs_out:
        tgt = r.get("target")
        if tgt:
            n = doc.by_rel.get(tgt["path"])
            if n is not None and n is not node and n not in out:
                out.append(n)
    return out


DEFAULT_LIMIT = 20


def gather(doc: Document, target: Node, depth: int = 1, limit: int = DEFAULT_LIMIT
           ) -> tuple[list[tuple[Node, str, int]], dict[str, int]]:
    """([(ノード, 役割, 段数)], {役割: 省いた件数})。役割は target / ancestor / reference / backref。

    参照先と逆参照はそれぞれ limit 件まで（0 なら無制限）。近い段・文書順のものから含める。
    """
    items: list[tuple[Node, str, int]] = [(target, "target", 0)]
    omitted = {"reference": 0, "backref": 0}
    seen = {target.rel}
    for a in target.ancestors():
        items.append((a, "ancestor", 0))
        seen.add(a.rel)
    count = 0
    frontier = [target]
    for d in range(1, depth + 1):
        nxt = []
        for n in frontier:
            for r in _refs_of(n, doc):
                if r.rel in seen:
                    continue
                seen.add(r.rel)
                if limit and count >= limit:
                    omitted["reference"] += 1
                    continue
                count += 1
                items.append((r, "reference", d))
                nxt.append(r)
        frontier = nxt
    count = 0
    for b in target.referenced_by:
        if b.rel in seen:
            continue
        seen.add(b.rel)
        if limit and count >= limit:
            omitted["backref"] += 1
            continue
        count += 1
        items.append((b, "backref", 1))
    return items, omitted


_ROLE_JA = {"target": "対象", "ancestor": "上位の章", "reference": "参照先", "backref": "逆参照"}


def _reason(n: Node, role: str, d: int, target: Node) -> str:
    if role == "target":
        return "指定されたノード（全文）"
    if role == "ancestor":
        return "対象の上位の章（タイトルのみ）"
    if role == "reference":
        return f"対象から{d}段たどった参照先" if d > 1 else "対象が参照している"
    return "対象を参照している"


def node_markdown(n: Node, doc: Document, full: bool) -> str:
    nir = irmod.node_ir(n, None, include_svg=False, with_children=False)
    key = f" [{', '.join(n.keys)}]" if n.keys else ""
    head = f"### {n.title}{key}\n\nファイル: `{n.rel}`"
    if not full:
        s = _summary(n)
        return head + ("\n\n要点: " + s if s else "")
    parts = [head]
    fields = {k: v for k, v in (n.data or {}).items() if k not in ("title", "blocks")}
    if fields:
        parts.append("フィールド: " + ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in fields.items()))
    for b in nir["blocks"]:
        origin = b.get("origin")
        note = ""
        if origin and origin.get("part", 0) == 0:
            note = f"<!-- {origin['type']} ブロック（blocks[{origin['index']}]）を展開したもの -->\n"
        elif not origin and b.get("src_path"):
            note = f"<!-- blocks[{b['src_path'][1]}] {b['type']} -->\n"
        md = re.sub(r'<a id="[^"]*"></a>\s*', "", render_md.block(b, raw_refs=True))
        parts.append(note + md)
    return "\n\n".join(parts)


def for_node(doc: Document, target: Node, depth: int = 1, full: bool = False, as_json: bool = False,
             limit: int = DEFAULT_LIMIT) -> str:
    items, omitted = gather(doc, target, depth, limit)
    if as_json:
        out = {"target": target.key or target.rel, "depth": depth, "full": full, "limit": limit,
               "omitted": omitted, "included": [], "nodes": []}
        for n, role, d in items:
            out["included"].append({"role": role, "path": n.rel, "key": n.key, "title": n.title,
                                    "depth": d, "reason": _reason(n, role, d, target)})
            if role == "ancestor":
                continue
            nir = irmod.node_ir(n, None, include_svg=False, with_children=False)
            if role != "target" and not full:
                nir = {"path": nir["path"], "title": nir["title"], "keys": nir["keys"], "summary": _summary(n)}
            out["nodes"].append(nir)
        return json.dumps(out, ensure_ascii=False, indent=2)
    lines = [f"# context: {target.key or target.rel}", "", "## 含めたもの", ""]
    for n, role, d in items:
        key = f"{n.key} " if n.key else ""
        lines.append(f"- {_ROLE_JA[role]}: {key}{n.title}（`{n.rel}`）— {_reason(n, role, d, target)}")
    for role in ("reference", "backref"):
        if omitted[role]:
            lines.append(f"- {_ROLE_JA[role]}: 他 {omitted[role]} 件（上限 {limit} 件。--limit で増やせます）")
    chain = " > ".join(a.title for a in target.ancestors())
    lines += ["", "## 対象", ""]
    if chain:
        lines += [f"上位の章: {chain}", ""]
    lines.append(node_markdown(target, doc, True))
    refs = [(n, d) for n, role, d in items if role == "reference"]
    backs = [n for n, role, d in items if role == "backref"]
    if refs:
        lines += ["", "## 参照先" + ("（全文）" if full else "（タイトルと要点）"), ""]
        lines += ["\n\n".join(node_markdown(n, doc, full) for n, _ in refs)]
    if backs:
        lines += ["", "## 逆参照" + ("（全文）" if full else "（タイトルと要点）"), ""]
        lines += ["\n\n".join(node_markdown(n, doc, full) for n in backs)]
    lines.append("")
    lines.append("参照は [[キー]] の記法のまま示しています。図は Mermaid ソースのみ（SVG は含めていません）。")
    return "\n".join(lines) + "\n"
