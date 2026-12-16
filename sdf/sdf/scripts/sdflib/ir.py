"""中間表現（IR）。参照の解決と逆参照の付与まで済んだ JSON 互換の dict。

レンダラは YAML を読まず、これだけを受け取る。
"""
from __future__ import annotations

import copy
import os
import xml.etree.ElementTree as ET

from . import __version__
from .diagrams import DiagramInfo, clean_svg, collect

IR_VERSION = 1


def _clean_inlines(nodes: list) -> list:
    out = []
    for nd in nodes:
        nd2 = {k: v for k, v in nd.items() if not k.startswith("_")}
        if nd2.get("t") == "ref":
            nd2.pop("raw", None)
            if nd2.get("doc") is None:
                nd2.pop("doc", None)
            if nd2.get("local") is None:
                nd2.pop("local", None)
            if nd2.get("label") is None:
                nd2.pop("label", None)
            nd2["resolved"] = "target" in nd2
        if "c" in nd2:
            nd2["c"] = _clean_inlines(nd2["c"])
        out.append(nd2)
    return out


def _clean_block(b: dict) -> dict:
    out = {}
    for k, v in b.items():
        if k in ("body", "caption") and isinstance(v, list):
            out[k] = _clean_inlines(v)
        elif k == "columns":
            out[k] = [_clean_inlines(c) for c in v]
        elif k == "rows":
            out[k] = [[_clean_inlines(c) for c in row] for row in v]
        elif k == "items":
            out[k] = _clean_items(v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _clean_items(items: list) -> list:
    return [{"body": _clean_inlines(it["body"]), "items": _clean_items(it["items"])} for it in items]


def node_ir(node, diagram_map: dict | None = None, include_svg: bool = True, project=None,
            with_children: bool = True) -> dict:
    blocks = []
    for b in node.blocks:
        cb = _clean_block(b)
        if b["type"] == "diagram" and diagram_map is not None:
            info: DiagramInfo | None = diagram_map.get(id(b))
            if info is not None:
                cb["diagram_id"] = info.id
                state = info.state
                cb["svg_status"] = state
                svg = None
                if include_svg and state in ("ok", "stale") and project is not None:
                    try:
                        with open(project.abs(info.svg_rel), encoding="utf-8") as fh:
                            svg = clean_svg(fh.read())
                    except (OSError, ET.ParseError):
                        svg = None
                if include_svg:
                    cb["svg"] = svg
        blocks.append(cb)
    out = {
        "path": node.rel,
        "title": node.title,
        "keys": list(node.keys),
        "anchor": node.anchor,
        "depth": node.depth,
        "fields": {k: copy.deepcopy(v) for k, v in (node.data or {}).items() if k not in ("title", "blocks")},
        "meta": [{"field": m["field"], "label": m["label"], "value": _clean_inlines(m["value"])} for m in node.meta],
        "blocks": blocks,
        "referenced_by": [{"path": n.rel, "key": n.key, "title": n.title, "anchor": n.anchor}
                          for n in node.referenced_by],
    }
    if with_children:
        out["children"] = [node_ir(c, diagram_map, include_svg, project) for c in node.children]
    return out


def build_ir(doc, infos: list[DiagramInfo] | None = None, include_svg: bool = True) -> dict:
    infos = infos if infos is not None else collect(doc)
    dmap = {id(i.block): i for i in infos}
    fmt = doc.format
    custom_templates = {}
    if fmt:
        for name, cb in fmt.blocks.items():
            if cb.templates:
                custom_templates[name] = dict(cb.templates)
    return {
        "sdf_ir_version": IR_VERSION,
        "generator": f"sdf {__version__}",
        "document": {
            "title": doc.meta.get("title", ""),
            "format": doc.meta.get("format"),
            "id": doc.meta.get("id"),
            "lang": doc.meta.get("lang", "ja"),
            "version": doc.meta.get("version"),
        },
        "custom_templates": custom_templates,
        "nodes": [node_ir(n, dmap, include_svg, doc.project) for n in doc.roots],
    }


def walk(nodes: list):
    for n in nodes:
        yield n
        yield from walk(n.get("children", []))


def project_name(doc) -> str:
    return os.path.basename(doc.project.root_dir)
