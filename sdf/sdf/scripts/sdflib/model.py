"""文書の読み込みと検証（第1〜4層）。結果は Document にまとめる。

第5層（図）は diagrams.py が Document を受け取って行う。
"""
from __future__ import annotations

import os
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any

from . import formats as fmtmod
from . import inline, schemas, yamlio
from .config import CONFIG_NAME, Project
from .issues import Issues

L_STRUCT, L_FORMAT, L_REF = 2, 3, 4


@dataclass
class Node:
    rel: str
    manifest: str
    entry_path: tuple
    parent: "Node | None" = None
    children: list["Node"] = field(default_factory=list)
    data: dict | None = None
    positions: dict = field(default_factory=dict)
    keys: list[str] = field(default_factory=list)
    anchor: str = ""
    blocks: list[dict] = field(default_factory=list)  # 展開済み・インライン解析済みのブロック
    meta: list[dict] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)  # ローカル名 -> アンカー
    refs_out: list[dict] = field(default_factory=list)   # この節点が持つ参照（インライン・構造化）
    referenced_by: list["Node"] = field(default_factory=list)
    ok: bool = False

    @property
    def depth(self) -> int:
        d, p = 0, self.parent
        while p is not None:
            d, p = d + 1, p.parent
        return d

    @property
    def title(self) -> str:
        if self.data and isinstance(self.data.get("title"), str):
            return self.data["title"]
        return posixpath.basename(self.rel)

    @property
    def key(self) -> str | None:
        return self.keys[0] if self.keys else None

    @property
    def label(self) -> str:
        return self.key or self.rel

    def ancestors(self) -> list["Node"]:
        out, p = [], self.parent
        while p is not None:
            out.append(p)
            p = p.parent
        return list(reversed(out))


@dataclass
class Document:
    project: Project
    issues: Issues
    meta: dict = field(default_factory=dict)
    format: fmtmod.Format | None = None
    roots: list[Node] = field(default_factory=list)
    nodes: list[Node] = field(default_factory=list)  # 文書順
    by_rel: dict[str, Node] = field(default_factory=dict)
    by_key: dict[str, Node] = field(default_factory=dict)
    manifests: list[str] = field(default_factory=list)

    def find(self, key_or_path: str) -> Node | None:
        if key_or_path in self.by_key:
            return self.by_key[key_or_path]
        p = key_or_path.replace("\\", "/").lstrip("./")
        return self.by_rel.get(p)


def path_anchor(rel: str) -> str:
    stem = rel[:-5] if rel.endswith(".yaml") else rel[:-4] if rel.endswith(".yml") else rel
    return "n-" + (re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") or "node")


# ---------------------------------------------------------------------------

def load_document(project: Project, issues: Issues | None = None) -> Document:
    issues = issues if issues is not None else Issues()
    doc = Document(project=project, issues=issues)
    root_rel = project.root_manifest
    if not os.path.isfile(project.abs(root_rel)):
        issues.error(L_STRUCT, "manifest.root_missing", f"ルートマニフェスト {root_rel} がありません", file=root_rel)
        return doc
    data, pos = yamlio.load_file(project.abs(root_rel), root_rel, issues)
    if data is None:
        return doc
    if not schemas.validate(schemas.ROOT_MANIFEST_SCHEMA, data, issues=issues, layer=L_STRUCT, file=root_rel,
                            positions=pos, rule_prefix="manifest"):
        return doc
    doc.meta = dict(data["document"])
    doc.manifests.append(root_rel)
    if doc.meta.get("format"):
        doc.format = fmtmod.load_format(project, doc.meta["format"], issues)
    _walk_entries(doc, data["children"], root_rel, ("children",), None, pos, {root_rel})
    for node in doc.nodes:
        _load_node(doc, node)
    _check_orphans(doc)
    _collect_keys(doc)
    _resolve_refs(doc)
    return doc


def _norm_rel(base_manifest: str, target: str) -> str | None:
    if target.startswith("/") or re.match(r"^[A-Za-z]:", target) or "\\" in target:
        return None
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(base_manifest), target))
    if joined.startswith("../") or joined == "..":
        return None
    return joined


def _walk_entries(doc: Document, entries: list, manifest: str, base_path: tuple, parent: Node | None,
                  pos: dict, stack: set) -> None:
    iss = doc.issues
    for i, entry in enumerate(entries):
        epath = base_path + (i,)
        if any(c in entry["file"] for c in "*?["):
            iss.error(L_STRUCT, "manifest.path_invalid",
                      f"パス {entry['file']} にワイルドカードは使えません。ファイルを1つずつ並べてください",
                      file=manifest, path=epath + ("file",), positions=pos)
            continue
        rel = _norm_rel(manifest, entry["file"])
        if rel is not None and not doc.project.is_inside(rel):
            rel = None
        if rel is None:
            iss.error(L_STRUCT, "manifest.path_invalid",
                      f"パス {entry['file']} は使えません（マニフェストからの相対パスで、プロジェクトの外を指さないこと。シンボリックリンクの先も含む）",
                      file=manifest, path=epath + ("file",), positions=pos)
            continue
        if not rel.endswith((".yaml", ".yml")):
            iss.error(L_STRUCT, "manifest.not_yaml", f"ノードは YAML ファイルにしてください: {entry['file']}",
                      file=manifest, path=epath + ("file",), positions=pos)
            continue
        if rel in doc.by_rel:
            other = doc.by_rel[rel]
            iss.error(L_STRUCT, "manifest.duplicate",
                      f"{rel} は2か所に登録されています（もう一方: {other.manifest}）",
                      file=manifest, path=epath + ("file",), positions=pos)
            continue
        if rel in doc.manifests:
            iss.error(L_STRUCT, "manifest.duplicate", f"{rel} はマニフェストとして使われています",
                      file=manifest, path=epath + ("file",), positions=pos)
            continue
        node = Node(rel=rel, manifest=manifest, entry_path=epath, parent=parent)
        doc.by_rel[rel] = node
        doc.nodes.append(node)
        (parent.children if parent else doc.roots).append(node)
        if not os.path.isfile(doc.project.abs(rel)):
            iss.error(L_STRUCT, "manifest.file_missing", f"ファイルがありません: {rel}",
                      file=manifest, path=epath + ("file",), positions=pos)
        ch = entry.get("children")
        if isinstance(ch, list):
            _walk_entries(doc, ch, manifest, epath + ("children",), node, pos, stack)
        elif isinstance(ch, str):
            sub = _norm_rel(manifest, ch)
            if sub is not None and not doc.project.is_inside(sub):
                sub = None
            if sub is None:
                iss.error(L_STRUCT, "manifest.path_invalid", f"パス {ch} は使えません",
                          file=manifest, path=epath + ("children",), positions=pos)
                continue
            if sub in stack:
                iss.error(L_STRUCT, "manifest.cycle", f"マニフェストが循環しています: {sub}",
                          file=manifest, path=epath + ("children",), positions=pos)
                continue
            if sub in doc.manifests or sub in doc.by_rel:
                iss.error(L_STRUCT, "manifest.duplicate", f"{sub} は2か所に登録されています",
                          file=manifest, path=epath + ("children",), positions=pos)
                continue
            if not os.path.isfile(doc.project.abs(sub)):
                iss.error(L_STRUCT, "manifest.file_missing", f"サブマニフェストがありません: {sub}",
                          file=manifest, path=epath + ("children",), positions=pos)
                continue
            doc.manifests.append(sub)
            sdata, spos = yamlio.load_file(doc.project.abs(sub), sub, iss)
            if sdata is None:
                continue
            if not schemas.validate(schemas.SUB_MANIFEST_SCHEMA, sdata, issues=iss, layer=L_STRUCT, file=sub,
                                    positions=spos, rule_prefix="manifest"):
                continue
            _walk_entries(doc, sdata["children"], sub, ("children",), node, spos, stack | {sub})


# ---------------------------------------------------------------------------

def _load_node(doc: Document, node: Node) -> None:
    iss = doc.issues
    abs_p = doc.project.abs(node.rel)
    if not os.path.isfile(abs_p):
        return
    data, pos = yamlio.load_file(abs_p, node.rel, iss)
    if data is None:
        return
    node.positions = pos
    if not schemas.validate(schemas.NODE_SCHEMA, data, issues=iss, layer=L_STRUCT, file=node.rel,
                            positions=pos, rule_prefix="node"):
        return
    node.data = data
    ok = True
    fmt = doc.format
    if fmt and fmt.node_schema:
        ok &= schemas.validate(fmt.node_schema, data, issues=iss, layer=L_FORMAT, file=node.rel,
                               positions=pos, rule_prefix="format")
    elif not fmt:
        extra = [k for k in data if k not in ("title", "blocks")]
        if extra and not doc.meta.get("format"):
            iss.warning(L_FORMAT, "format.none_extra_fields",
                        f"フォーマットが指定されていないため、次のフィールドは使われません: {', '.join(extra)}",
                        file=node.rel, path=(extra[0],), positions=pos)

    node.anchor = path_anchor(node.rel)  # キーが決まったら _collect_keys で置き換える
    names_seen: dict[str, int] = {}
    out_blocks: list[dict] = []
    for bi, block in enumerate(data.get("blocks") or []):
        bpath = ("blocks", bi)
        btype = block.get("type")
        name = block.get("name")
        if isinstance(name, str):
            if name in names_seen:
                iss.error(L_STRUCT, "block.name_duplicate", f"ローカル名 {name} が同じノードで重複しています",
                          file=node.rel, path=bpath + ("name",), positions=pos)
                ok = False
            names_seen[name] = bi
        if btype in schemas.BASIC_BLOCK_TYPES:
            if not schemas.validate(schemas.BLOCK_SCHEMAS[btype], block, issues=iss, layer=L_STRUCT, file=node.rel,
                                    base_path=bpath, positions=pos, rule_prefix="block"):
                ok = False
                continue
            if not _extra_block_checks(iss, node, block, bpath, pos):
                ok = False
                continue
            out_blocks.append({"src": block, "path": bpath, "origin": None})
        elif fmt and btype in fmt.blocks:
            cb = fmt.blocks[btype]
            if name is not None and not (isinstance(name, str) and re.match(schemas.LOCAL_NAME_PATTERN, name)):
                iss.error(L_STRUCT, "block.name_invalid", "ローカル名は英数字・_・- で書いてください",
                          file=node.rel, path=bpath + ("name",), positions=pos)
                ok = False
                continue
            payload = fmtmod.custom_payload(block)
            if not schemas.validate(cb.schema, payload, issues=iss, layer=L_FORMAT, file=node.rel,
                                    base_path=bpath, positions=pos, rule_prefix="format"):
                ok = False
                continue
            try:
                expanded = fmtmod.expand_block(cb, block)
            except fmtmod.ExpandError as exc:
                iss.error(L_FORMAT, "format.expand_failed", f"{btype} ブロックを展開できません: {exc}",
                          file=node.rel, path=bpath, positions=pos)
                ok = False
                continue
            good = True
            for ei, eb in enumerate(expanded):
                et = eb.get("type") if isinstance(eb, dict) else None
                if et not in schemas.BASIC_BLOCK_TYPES:
                    iss.error(L_FORMAT, "format.expand_invalid",
                              f"{btype} ブロックの展開結果[{ei}]が基本ブロックではありません（type: {et}）",
                              file=node.rel, path=bpath, positions=pos)
                    good = False
                    continue
                sub_iss = Issues()
                if not schemas.validate(schemas.BLOCK_SCHEMAS[et], eb, issues=sub_iss, layer=L_FORMAT, file=node.rel):
                    e = sub_iss.errors[0]
                    iss.error(L_FORMAT, "format.expand_invalid",
                              f"{btype} ブロックの展開結果[{ei}]（{et}）が不正です: {e.path or ''} {e.message}",
                              file=node.rel, path=bpath, positions=pos)
                    good = False
            if not good:
                ok = False
                continue
            for ei, eb in enumerate(expanded):
                eb = dict(eb)
                eb.pop("name", None)
                if ei == 0 and isinstance(name, str):
                    eb["name"] = name
                out_blocks.append({"src": eb, "path": bpath,
                                   "origin": {"type": btype, "index": bi, "part": ei, "count": len(expanded),
                                              "data": payload if ei == 0 else None}})
        else:
            iss.error(L_STRUCT, "block.unknown_type",
                      f"ブロックの種類 {btype} はありません（基本: {', '.join(schemas.BASIC_BLOCK_TYPES)}"
                      + (f"、独自: {', '.join(fmt.blocks)}" if fmt and fmt.blocks else "") + "）",
                      file=node.rel, path=bpath + ("type",), positions=pos)
            ok = False

    node.blocks = [_to_ir_block(doc, node, b) for b in out_blocks]
    node.ok = ok


def _extra_block_checks(iss: Issues, node: Node, block: dict, bpath: tuple, pos: dict) -> bool:
    ok = True
    if block["type"] == "table":
        ncol = len(block["columns"])
        for ri, row in enumerate(block["rows"]):
            if len(row) != ncol:
                iss.error(L_STRUCT, "block.table_row_length",
                          f"列の数が見出し（{ncol}列）と合いません（{len(row)}列）",
                          file=node.rel, path=bpath + ("rows", ri), positions=pos)
                ok = False
    if block["type"] == "diagram":
        src = block["source"].strip()
        if not src:
            iss.error(L_STRUCT, "block.diagram_empty", "図のソースが空です", file=node.rel,
                      path=bpath + ("source",), positions=pos)
            ok = False
    return ok


def _inl(doc: Document, node: Node, text: Any, path: tuple, origin) -> list:
    if text is None:
        return []
    if not isinstance(text, str):
        if isinstance(text, bool):
            text = "true" if text else "false"
        else:
            text = str(text)
    problems: list = []
    nodes = inline.parse(text, problems)
    where = path if origin is None else path
    suffix = "" if origin is None else f"（{origin['type']} ブロックの展開結果）"
    for p in problems:
        doc.issues.add(p.severity, L_STRUCT, p.rule, p.message + suffix, file=node.rel, path=where,
                       positions=node.positions)
    for r in inline.iter_refs(nodes):
        r["_path"] = where
        node.refs_out.append(r)
    return nodes


def _list_items(doc, node, items, path, origin) -> list:
    out = []
    for i, it in enumerate(items):
        p = path if origin else path + (i,)
        if isinstance(it, str):
            out.append({"body": _inl(doc, node, it, p, origin), "items": []})
        else:
            out.append({"body": _inl(doc, node, it.get("body"), p + (("body",) if not origin else ()), origin),
                        "items": _list_items(doc, node, it.get("items") or [],
                                             p + (("items",) if not origin else ()), origin)})
    return out


def _to_ir_block(doc: Document, node: Node, b: dict) -> dict:
    src, bpath, origin = b["src"], b["path"], b["origin"]
    t = src["type"]

    def fp(*parts):
        return bpath if origin else bpath + parts

    out: dict = {"type": t}
    if src.get("name"):
        out["name"] = src["name"]
    if t == "text":
        out["body"] = _inl(doc, node, src["body"], fp("body"), origin)
    elif t == "note":
        out["level"] = src.get("level", "info")
        out["body"] = _inl(doc, node, src["body"], fp("body"), origin)
    elif t == "list":
        out["ordered"] = bool(src.get("ordered", False))
        out["items"] = _list_items(doc, node, src["items"], fp("items"), origin)
    elif t == "table":
        if "caption" in src:
            out["caption"] = _inl(doc, node, src["caption"], fp("caption"), origin)
        out["columns"] = [_inl(doc, node, c, fp("columns", i), origin) for i, c in enumerate(src["columns"])]
        out["rows"] = [[_inl(doc, node, c, fp("rows", ri, ci), origin) for ci, c in enumerate(row)]
                       for ri, row in enumerate(src["rows"])]
    elif t == "code":
        out["lang"] = src.get("lang", "")
        out["body"] = src["body"]
        if "caption" in src:
            out["caption"] = _inl(doc, node, src["caption"], fp("caption"), origin)
    elif t == "diagram":
        out["lang"] = src.get("lang", "mermaid")
        out["source"] = src["source"]
        if "caption" in src:
            out["caption"] = _inl(doc, node, src["caption"], fp("caption"), origin)
    out["src_path"] = list(bpath) if not origin else list(bpath)
    if origin:
        out["origin"] = {k: v for k, v in origin.items() if v is not None}
    return out


# ---------------------------------------------------------------------------

def _check_orphans(doc: Document) -> None:
    proj = doc.project
    used = set(doc.by_rel) | set(doc.manifests) | {CONFIG_NAME}
    # 設定のディレクトリはパスの区切りで判定する（formats-old/ は formats/ に含めない）。ignore は前方一致。
    skip_dirs = [d.rstrip("/") for d in (proj.formats_dir, proj.output_dir, proj.diagrams_dir)]
    ignore = [p for p in (proj.config.get("ignore") or []) if p]

    def skipped(rel: str) -> bool:
        return any(rel == d or rel.startswith(d + "/") for d in skip_dirs) or any(rel.startswith(p) for p in ignore)

    for dirpath, dirnames, filenames in os.walk(proj.root_dir):
        rel_dir = os.path.relpath(dirpath, proj.root_dir).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "__pycache__")
                             and not skipped((rel_dir + "/" + d).lstrip("/")))
        for fn in sorted(filenames):
            if fn.startswith(".") or not fn.endswith((".yaml", ".yml")):
                continue
            rel = (rel_dir + "/" + fn).lstrip("/")
            if rel in used or skipped(rel):
                continue
            doc.issues.warning(L_STRUCT, "manifest.orphan",
                               f"{rel} はどのマニフェストにも登録されていません（new で登録するか、不要なら削除）",
                               file=rel)


def _collect_keys(doc: Document) -> None:
    fmt = doc.format
    iss = doc.issues
    for node in doc.nodes:
        if node.data is None or not fmt:
            continue
        for fld in fmt.reference_fields:
            if fld not in node.data:
                continue
            val = node.data[fld]
            if not isinstance(val, str):
                iss.error(L_REF, "ref.key_type", f"参照キー {fld} は文字列にしてください", file=node.rel,
                          path=(fld,), positions=node.positions)
                continue
            prob = inline.key_problem(val)
            if prob:
                iss.error(L_REF, "ref.key_invalid", f"参照キー {val!r} は使えません: {prob}", file=node.rel,
                          path=(fld,), positions=node.positions)
                continue
            if val in doc.by_key:
                other = doc.by_key[val]
                iss.error(L_REF, "ref.key_duplicate", f"参照キー {val} が重複しています（もう一方: {other.rel}）",
                          file=node.rel, path=(fld,), positions=node.positions)
                continue
            doc.by_key[val] = node
            node.keys.append(val)
        if node.keys:
            node.anchor = node.keys[0]
            for b in node.blocks:
                if b.get("name"):
                    b["anchor"] = f"{node.anchor}--{b['name']}"
    for node in doc.nodes:
        for b in node.blocks:
            if b.get("name") and "anchor" not in b:
                b["anchor"] = f"{node.anchor}--{b['name']}"
        node.names = {b["name"]: b["anchor"] for b in node.blocks if b.get("name")}
    _check_anchors(doc)


def _check_anchors(doc: Document) -> None:
    """HTML の id と Markdown のアンカーになる値が文書全体で一意かを確かめる。

    参照キーのないノードはパスからアンカーを作る（x/y.yaml と x-y.yaml はどちらも n-x-y）ため、
    パス由来・キー由来・ブロック名由来のアンカーがぶつかることがある。
    """
    seen: dict[str, str] = {}
    for node in doc.nodes:
        items = []
        if node.data is not None and getattr(node, "anchor", None):
            key_path = (doc.format.reference_fields[0],) if node.keys and doc.format else ()
            items.append((node.anchor, key_path, f"ノード {node.rel}"))
        for b in node.blocks:
            if b.get("anchor") and b.get("name"):
                items.append((b["anchor"], tuple(b.get("src_path") or ()) + ("name",), f"{node.rel} のブロック {b['name']}"))
        for anchor, path, label in items:
            low = anchor
            if low in seen:
                doc.issues.error(L_REF, "ref.anchor_duplicate",
                                 f"アンカー {anchor} が {seen[low]} と重複しています。参照キーを付けるか、ファイル名かブロック名を変えてください",
                                 file=node.rel, path=path, positions=node.positions)
            else:
                seen[low] = label


def _structured_refs(doc: Document, node: Node) -> None:
    fmt = doc.format
    if not fmt or node.data is None:
        return
    if fmt.node_schema:
        for path, val in fmtmod.find_ref_values(fmt.node_schema, node.data):
            if path and path[0] == "blocks":
                continue
            r = inline.parse_ref(val)
            r["_path"] = path
            r["_structured"] = True
            node.refs_out.append(r)
    for bi, block in enumerate(node.data.get("blocks") or []):
        cb = fmt.blocks.get(block.get("type")) if isinstance(block, dict) else None
        if not cb:
            continue
        for path, val in fmtmod.find_ref_values(cb.schema, fmtmod.custom_payload(block)):
            r = inline.parse_ref(val)
            r["_path"] = ("blocks", bi) + path
            r["_structured"] = True
            node.refs_out.append(r)


def _resolve_refs(doc: Document) -> None:
    iss = doc.issues
    for node in doc.nodes:
        for b in node.blocks:
            if b.get("name") and "anchor" not in b:
                b["anchor"] = f"{node.anchor}--{b['name']}"
        node.names = {b["name"]: b["anchor"] for b in node.blocks if b.get("name")}
    for node in doc.nodes:
        _structured_refs(doc, node)
        if doc.format and node.data is not None:
            node.meta = _build_meta(doc, node)
    unloaded = any(n.data is None for n in doc.nodes)
    for node in doc.nodes:
        for r in node.refs_out:
            path = r.get("_path")
            kind = "フィールド" if r.get("_structured") else "参照"
            if r.get("doc"):
                iss.warning(L_REF, "ref.cross_document",
                            f"文書をまたぐ参照 [[{r['raw']}]] はまだ解決できません（記法のみ予約）",
                            file=node.rel, path=path, positions=node.positions)
                r["display"] = r.get("label") or f"{r['doc']}:{r['key']}"
                continue
            target = doc.by_key.get(r["key"])
            if target is None:
                hint = ""
                if r["key"] in doc.by_rel:
                    hint = "（パスでは参照できません。参照キーを使ってください）"
                elif unloaded:
                    hint = "（読み込めなかったノードがあります。先にそのエラーを直すと解消する場合があります）"
                iss.error(L_REF, "ref.broken", f"{kind} [[{r['raw']}]] の参照先キー {r['key']} がありません{hint}",
                          file=node.rel, path=path, positions=node.positions)
                r["display"] = r.get("label") or r["key"]
                continue
            anchor = target.anchor
            display = r.get("label")
            if r.get("local"):
                if r["local"] not in target.names:
                    iss.error(L_REF, "ref.broken_local",
                              f"{kind} [[{r['raw']}]] のローカル名 {r['local']} が {target.label} にありません",
                              file=node.rel, path=path, positions=node.positions)
                    r["display"] = display or f"{target.title}#{r['local']}"
                    continue
                anchor = target.names[r["local"]]
                display = display or f"{target.title}#{r['local']}"
            r["display"] = display or target.title
            r["target"] = {"path": target.rel, "key": target.key, "anchor": anchor, "title": target.title}
            if target is not node and node not in target.referenced_by:
                target.referenced_by.append(node)
    order = {n.rel: i for i, n in enumerate(doc.nodes)}
    for node in doc.nodes:
        node.referenced_by.sort(key=lambda n: order[n.rel])


def _build_meta(doc: Document, node: Node) -> list[dict]:
    fmt = doc.format
    ref_paths = {}
    for r in node.refs_out:
        if r.get("_structured") and r.get("_path") and r["_path"][0] != "blocks":
            ref_paths.setdefault(r["_path"][0], []).append(r)
    out = []
    for df in fmt.display_fields:
        f = df["field"]
        if f not in node.data:
            continue
        label = df.get("label", f)
        if f in ref_paths:
            value: list = []
            for i, r in enumerate(ref_paths[f]):
                if i:
                    value.append({"t": "text", "v": ", "})
                value.append(r)
        else:
            v = node.data[f]
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v)
            elif isinstance(v, bool):
                v = "はい" if v else "いいえ"
            value = [{"t": "text", "v": "" if v is None else str(v)}]
        out.append({"field": f, "label": label, "value": value})
    return out
