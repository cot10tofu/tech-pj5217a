"""HTML レンダラ。中間表現から1ファイルで完結する HTML を作る。"""
from __future__ import annotations

import html
import json
import os
import re
from urllib.parse import quote

from . import diagrams
from .config import ASSETS_DIR
from .formats import render_template

E = html.escape


def _href_anchor(anchor: str) -> str:
    return "#" + quote(anchor, safe="-_.~")


def inlines(nodes: list) -> str:
    out = []
    for nd in nodes:
        t = nd["t"]
        if t == "text":
            out.append(E(nd["v"]))
        elif t == "br":
            out.append("<br>")
        elif t == "code":
            out.append(f"<code>{E(nd['v'])}</code>")
        elif t == "strong":
            out.append(f"<strong>{inlines(nd['c'])}</strong>")
        elif t == "link":
            href = nd["href"]
            ext = href.lower().startswith(("http://", "https://"))
            rel = ' rel="noopener noreferrer"' if ext else ""
            out.append(f'<a href="{E(href)}"{rel}>{inlines(nd["c"])}</a>')
        elif t == "ref":
            disp = E(nd.get("display") or nd.get("label") or nd.get("key", ""))
            if nd.get("resolved"):
                tgt = nd["target"]
                title = E(f"{tgt.get('key') or tgt['path']}: {tgt['title']}")
                out.append(f'<a class="sdf-ref" href="{_href_anchor(tgt["anchor"])}" title="{title}">{disp}</a>')
            else:
                out.append(f'<span class="sdf-ref sdf-ref-broken">{disp}</span>')
    return "".join(out)


def _items(items: list, ordered: bool) -> str:
    tag = "ol" if ordered else "ul"
    lis = []
    for it in items:
        sub = _items(it["items"], ordered) if it["items"] else ""
        lis.append(f"<li>{inlines(it['body'])}{sub}</li>")
    return f"<{tag}>" + "".join(lis) + f"</{tag}>"


def _diagram(b: dict, idx: int) -> str:
    anchor = b.get("anchor") or f"d{idx}"
    src = b["source"]
    cap = f"<figcaption>{inlines(b['caption'])}</figcaption>" if b.get("caption") else ""
    status = b.get("svg_status")
    svg = b.get("svg")
    parts = [f'<figure class="sdf-figure"{_id(b)} data-diagram="{E(b.get("diagram_id", ""))}">']
    if svg and status in ("ok", "stale"):
        try:
            parts.append(f'<div class="sdf-svg">{diagrams.embed_svg(svg, "d-" + re.sub(r"[^A-Za-z0-9_-]", "_", anchor))}</div>')
        except Exception:  # 壊れた SVG は表示しない（検証で弾かれているはず）
            svg = None
        if status == "stale":
            parts.append('<p class="sdf-warning">この図は最新の Mermaid ソースから作り直されていません（前回の図を表示しています）。</p>')
    if not svg or status not in ("ok", "stale"):
        msg = "図の SVG がまだないため、Mermaid のソースを表示しています。" if status != "fallback" else \
            "図を SVG に変換できなかったため、Mermaid のソースを表示しています。"
        parts.append(f'<p class="sdf-warning">{msg}</p>')
    parts.append(cap)
    open_attr = "" if (svg and status in ("ok", "stale")) else " open"
    parts.append(
        f'<details class="sdf-mermaid"{open_attr}><summary>Mermaid ソース</summary>'
        f'<pre class="sdf-mermaid-src">{E(src)}</pre>'
        f'<button type="button" class="sdf-mermaid-render">Mermaidで描画</button>'
        f'<div class="sdf-mermaid-out"></div></details>'
    )
    parts.append("</figure>")
    return "".join(parts)


def _id(b: dict) -> str:
    return f' id="{E(b["anchor"])}"' if b.get("anchor") else ""


def block(b: dict, idx: int, templates: dict) -> str:
    origin = b.get("origin")
    if origin and origin.get("type") in templates and "html" in templates[origin["type"]]:
        if origin.get("part", 0) != 0:
            return ""
        data = dict(origin.get("data") or {})
        body = render_template(templates[origin["type"]]["html"], [data], escape=E)
        return f'<div class="sdf-custom sdf-custom-{E(origin["type"])}"{_id(b)}>{body}</div>'
    t = b["type"]
    if t == "text":
        return f'<p class="sdf-text"{_id(b)}>{inlines(b["body"])}</p>'
    if t == "note":
        lvl = b.get("level", "info")
        label = {"info": "補足", "warning": "注意", "danger": "警告"}.get(lvl, "補足")
        return (f'<aside class="sdf-note sdf-note-{E(lvl)}"{_id(b)}><span class="sdf-note-label">{label}</span>'
                f'<p>{inlines(b["body"])}</p></aside>')
    if t == "list":
        return f'<div class="sdf-list"{_id(b)}>{_items(b["items"], b.get("ordered", False))}</div>'
    if t == "table":
        cap = f"<caption>{inlines(b['caption'])}</caption>" if b.get("caption") else ""
        head = "".join(f"<th>{inlines(c)}</th>" for c in b["columns"])
        rows = "".join("<tr>" + "".join(f"<td>{inlines(c)}</td>" for c in row) + "</tr>" for row in b["rows"])
        return (f'<div class="sdf-table-wrap"><table class="sdf-table"{_id(b)}>{cap}<thead><tr>{head}</tr></thead>'
                f"<tbody>{rows}</tbody></table></div>")
    if t == "code":
        cap = f'<div class="sdf-code-caption">{inlines(b["caption"])}</div>' if b.get("caption") else ""
        lang = b.get("lang") or ""
        cls = f' class="language-{E(lang)}"' if lang else ""
        return f'<div class="sdf-code"{_id(b)}>{cap}<pre><code{cls}>{E(b["body"])}</code></pre></div>'
    if t == "diagram":
        return _diagram(b, idx)
    return ""


def _node(n: dict, templates: dict, counter: list) -> str:
    level = min(n["depth"] + 2, 6)
    key_badges = "".join(f'<span class="sdf-key">{E(k)}</span>' for k in n["keys"])
    parts = [f'<section class="sdf-section" id="{E(n["anchor"])}" data-path="{E(n["path"])}">',
             f'<h{level} class="sdf-title">{key_badges}{E(n["title"])}</h{level}>']
    if n["meta"]:
        rows = "".join(f"<tr><th>{E(m['label'])}</th><td>{inlines(m['value'])}</td></tr>" for m in n["meta"])
        parts.append(f'<table class="sdf-meta"><tbody>{rows}</tbody></table>')
    for b in n["blocks"]:
        counter[0] += 1
        parts.append(block(b, counter[0], templates))
    if n["referenced_by"]:
        links = "".join(f'<li><a href="{_href_anchor(r["anchor"])}">'
                        + (f'<span class="sdf-key">{E(r["key"])}</span>' if r.get("key") else "")
                        + f'{E(r["title"])}</a></li>' for r in n["referenced_by"])
        parts.append(f'<nav class="sdf-refby" aria-label="被参照"><span class="sdf-refby-label">この項目を参照している箇所</span><ul>{links}</ul></nav>')
    for c in n.get("children", []):
        parts.append(_node(c, templates, counter))
    parts.append("</section>")
    return "".join(parts)


def _toc(nodes: list) -> str:
    if not nodes:
        return ""
    lis = []
    for n in nodes:
        key = f'<span class="sdf-key">{E(n["keys"][0])}</span>' if n["keys"] else ""
        lis.append(f'<li><a href="{_href_anchor(n["anchor"])}">{key}{E(n["title"])}</a>{_toc(n.get("children", []))}</li>')
    return "<ol>" + "".join(lis) + "</ol>"


_SCRIPT = """
(function(){
  var CDN = %CDN%;
  var loading = null;
  function load(){
    if (window.mermaid) return Promise.resolve(window.mermaid);
    if (loading) return loading;
    loading = new Promise(function(resolve, reject){
      var s = document.createElement('script');
      s.src = CDN.url; s.integrity = CDN.integrity; s.crossOrigin = 'anonymous';
      s.onload = function(){
        try { window.mermaid.initialize({startOnLoad:false, securityLevel:'strict'}); } catch(e) {}
        resolve(window.mermaid);
      };
      s.onerror = function(){ loading = null; reject(new Error('mermaid.js を読み込めませんでした')); };
      document.head.appendChild(s);
    });
    return loading;
  }
  var n = 0;
  document.addEventListener('click', function(ev){
    var btn = ev.target.closest && ev.target.closest('.sdf-mermaid-render');
    if (!btn) return;
    var box = btn.closest('.sdf-mermaid');
    var out = box.querySelector('.sdf-mermaid-out');
    var src = box.querySelector('.sdf-mermaid-src').textContent;
    btn.disabled = true; out.textContent = '描画しています…';
    load().then(function(m){ return m.render('sdf-mmd-' + (++n), src); })
      .then(function(r){ out.innerHTML = r.svg; })
      .catch(function(e){ out.textContent = '描画できませんでした: ' + (e && e.message ? e.message : e); })
      .then(function(){ btn.disabled = false; });
  });
})();
"""


def render(ir: dict, project) -> str:
    with open(os.path.join(ASSETS_DIR, "template.html"), encoding="utf-8") as fh:
        tpl = fh.read()
    with open(os.path.join(ASSETS_DIR, "theme.css"), encoding="utf-8") as fh:
        css = fh.read()
    theme = project.config.get("theme")
    if theme:
        with open(project.abs(theme), encoding="utf-8") as fh:
            css += "\n/* --- プロジェクトのテーマ --- */\n" + fh.read()
    docm = ir["document"]
    templates = ir.get("custom_templates") or {}
    counter = [0]
    body = "".join(_node(n, templates, counter) for n in ir["nodes"])
    cdn = json.dumps(project.mermaid_cdn).replace("</", "<\\/")
    subtitle = " · ".join(x for x in [docm.get("format") or "", str(docm.get("version") or "")] if x)
    repl = {
        "lang": E(docm.get("lang") or "ja"),
        "title": E(docm.get("title") or ""),
        "subtitle": E(subtitle),
        "css": re.sub(r"</(?=style)", r"<\\/", css, flags=re.I),
        "toc": _toc(ir["nodes"]),
        "body": body,
        "script": _SCRIPT.replace("%CDN%", cdn),
        "generator": E(ir.get("generator", "sdf")),
    }
    return re.sub(r"<!--SDF:(\w+)-->", lambda m: repl.get(m.group(1), ""), tpl)
