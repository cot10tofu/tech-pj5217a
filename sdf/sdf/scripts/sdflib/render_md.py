"""Markdown（GFM）レンダラ。図は ```mermaid、参照は文書内アンカーへのリンク。"""
from __future__ import annotations

import re
from urllib.parse import quote

from .formats import render_template

_ESC = re.compile(r"([\\`*_\[\]<>|~])")


def esc(s: str, table: bool = False) -> str:
    s = _ESC.sub(r"\\\1", s)
    return s


def _line_start_escape(s: str) -> str:
    # 行頭の # - + 1. > を見出しやリストと誤解されないようにする
    return re.sub(r"(?m)^(\s*)([#>+\-=]|\d+[.)])", lambda m: m.group(1) + "\\" + m.group(2), s)


def _href(anchor: str) -> str:
    return "#" + quote(anchor, safe="-_.~")


def inlines(nodes: list, table: bool = False, raw_refs: bool = False) -> str:
    out = []
    for nd in nodes:
        t = nd["t"]
        if t == "text":
            out.append(esc(nd["v"], table))
        elif t == "br":
            out.append("<br>")
        elif t == "code":
            v = nd["v"]
            ticks = "`"
            while ticks in v:
                ticks += "`"
            pad = " " if v.startswith("`") or v.endswith("`") else ""
            v2 = v.replace("|", "\\|") if table else v
            out.append(f"{ticks}{pad}{v2}{pad}{ticks}")
        elif t == "strong":
            out.append(f"**{inlines(nd['c'], table, raw_refs)}**")
        elif t == "link":
            href = nd["href"].replace(")", "%29").replace(" ", "%20")
            out.append(f"[{inlines(nd['c'], table, raw_refs)}]({href})")
        elif t == "ref":
            if raw_refs:
                raw = nd["key"]
                if nd.get("doc"):
                    raw = f"{nd['doc']}:{raw}"
                if nd.get("local"):
                    raw += "#" + nd["local"]
                if nd.get("label"):
                    raw += "|" + nd["label"]
                out.append(f"[[{raw}]]".replace("|", "\\|") if table else f"[[{raw}]]")
                continue
            disp = esc(nd.get("display") or nd.get("label") or nd.get("key", ""), table)
            if nd.get("resolved"):
                out.append(f"[{disp}]({_href(nd['target']['anchor'])})")
            else:
                out.append(disp)
    s = "".join(out)
    return s if table else _line_start_escape(s)


def _items(items: list, ordered: bool, indent: int, raw_refs: bool) -> list[str]:
    lines = []
    for i, it in enumerate(items, 1):
        bullet = f"{i}." if ordered else "-"
        body = inlines(it["body"], raw_refs=raw_refs).replace("\n", " ")
        lines.append(" " * indent + f"{bullet} {body}")
        if it["items"]:
            lines += _items(it["items"], ordered, indent + len(bullet) + 1, raw_refs)
    return lines


def _fence(body: str, lang: str) -> str:
    fence = "```"
    while fence in body:
        fence += "`"
    return f"{fence}{lang}\n{body.rstrip(chr(10))}\n{fence}"


def _anchor_tag(anchor: str | None) -> str:
    return f'<a id="{anchor}"></a>' if anchor else ""


def block(b: dict, templates: dict | None = None, raw_refs: bool = False, include_svg_note: bool = True) -> str:
    templates = templates or {}
    origin = b.get("origin")
    if origin and origin.get("type") in templates and "markdown" in templates[origin["type"]]:
        if origin.get("part", 0) != 0:
            return ""
        data = dict(origin.get("data") or {})
        return _anchor_tag(b.get("anchor")) + render_template(templates[origin["type"]]["markdown"], [data],
                                                              escape=lambda s: esc(s)).strip()
    t = b["type"]
    a = _anchor_tag(b.get("anchor"))
    if t == "text":
        return a + inlines(b["body"], raw_refs=raw_refs)
    if t == "note":
        kind = {"info": "NOTE", "warning": "WARNING", "danger": "CAUTION"}.get(b.get("level", "info"), "NOTE")
        body = inlines(b["body"], raw_refs=raw_refs).replace("<br>", "<br>\n")
        lines = [f"> [!{kind}]"] + ["> " + ln for ln in body.split("\n")]
        return (a + "\n" if a else "") + "\n".join(lines)
    if t == "list":
        return (a + "\n\n" if a else "") + "\n".join(_items(b["items"], b.get("ordered", False), 0, raw_refs))
    if t == "table":
        out = []
        if a:
            out.append(a + "\n")
        if b.get("caption"):
            out.append(f"**{inlines(b['caption'], raw_refs=raw_refs)}**\n")
        out.append("| " + " | ".join(inlines(c, True, raw_refs) for c in b["columns"]) + " |")
        out.append("|" + "|".join(" --- " for _ in b["columns"]) + "|")
        for row in b["rows"]:
            out.append("| " + " | ".join(inlines(c, True, raw_refs) for c in row) + " |")
        return "\n".join(out)
    if t == "code":
        cap = f"*{inlines(b['caption'], raw_refs=raw_refs)}*\n\n" if b.get("caption") else ""
        return (a + "\n\n" if a else "") + cap + _fence(b["body"], b.get("lang") or "")
    if t == "diagram":
        cap = f"\n\n*{inlines(b['caption'], raw_refs=raw_refs)}*" if b.get("caption") else ""
        return (a + "\n\n" if a else "") + _fence(b["source"], b.get("lang") or "mermaid") + cap
    return ""


def node(n: dict, templates: dict, level_base: int = 2, with_children: bool = True) -> str:
    level = min(n["depth"] + level_base, 6)
    keys = "".join(f" `{k}`" for k in n["keys"])
    parts = [f'{"#" * level} <a id="{n["anchor"]}"></a>{esc(n["title"])}{keys}']
    if n["meta"]:
        parts.append("| 項目 | 値 |\n| --- | --- |\n" + "\n".join(
            f"| {esc(m['label'], True)} | {inlines(m['value'], True)} |" for m in n["meta"]))
    for b in n["blocks"]:
        s = block(b, templates)
        if s:
            parts.append(s)
    if n["referenced_by"]:
        links = ", ".join(f"[{esc((r['key'] + ' ') if r.get('key') else '')}{esc(r['title'])}]({_href(r['anchor'])})"
                          for r in n["referenced_by"])
        parts.append(f"*被参照: {links}*")
    out = "\n\n".join(parts)
    if with_children:
        for c in n.get("children", []):
            out += "\n\n" + node(c, templates, level_base)
    return out


def render(ir: dict) -> str:
    d = ir["document"]
    templates = ir.get("custom_templates") or {}
    head = [f"# {esc(d.get('title') or '')}"]
    toc = []

    def walk(ns, depth):
        for n in ns:
            key = f"`{n['keys'][0]}` " if n["keys"] else ""
            toc.append("  " * depth + f"- [{key}{esc(n['title'])}]({_href(n['anchor'])})")
            walk(n.get("children", []), depth + 1)

    walk(ir["nodes"], 0)
    if toc:
        head.append("## 目次\n\n" + "\n".join(toc))
    body = "\n\n".join(node(n, templates) for n in ir["nodes"])
    return "\n\n".join(head + [body]).rstrip() + "\n"
