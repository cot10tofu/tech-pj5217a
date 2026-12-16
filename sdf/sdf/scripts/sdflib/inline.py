"""インライン記法（Markdown のサブセット）と参照記法の解析。

使える記法:
  **太字**、`インラインコード`、[表示](URL)、[[キー]]、[[キー|表示]]、
  [[キー#ローカル名]]、[[キー#ローカル名|表示]]、[[文書ID:キー]]（予約のみ）
  \\ で次の1文字をそのまま書ける。改行は改行（<br>）として扱う。

結果はノードの配列:
  {"t": "text", "v": str}
  {"t": "br"}
  {"t": "strong", "c": [...]}
  {"t": "code", "v": str}
  {"t": "link", "href": str, "c": [...]}
  {"t": "ref", "key": str, "local": str|None, "doc": str|None, "label": str|None, "raw": str}
"""
from __future__ import annotations

import re

SAFE_SCHEMES = ("http://", "https://", "mailto:")
_BLOCK_LIKE = re.compile(r"^\s{0,3}(#{1,6}\s|[-*+]\s|\d+[.)]\s|>\s|```)")
_KEY_BAD = re.compile(r"[\[\]|#\s]")


class Problem:
    __slots__ = ("severity", "rule", "message")

    def __init__(self, severity: str, rule: str, message: str):
        self.severity, self.rule, self.message = severity, rule, message


def _push_text(out: list, s: str) -> None:
    if not s:
        return
    if out and out[-1]["t"] == "text":
        out[-1]["v"] += s
    else:
        out.append({"t": "text", "v": s})


def is_safe_href(href: str) -> bool:
    h = href.strip()
    low = h.lower()
    if h.startswith(("//", "\\\\", "/\\", "\\/")):
        return False  # プロトコル相対（//host/...）は外部リンクなのでスキームを明記させる
    if low.startswith(SAFE_SCHEMES):
        return True
    if ":" in h.split("/")[0].split("?")[0].split("#")[0]:
        return False  # 不明なスキーム（javascript: など）
    return True  # 相対パス・アンカー


def parse_ref(raw: str) -> dict:
    inner = raw
    label = None
    if "|" in inner:
        inner, label = inner.split("|", 1)
        label = label.strip() or None
    doc = None
    target = inner.strip()
    head = target.split("#", 1)[0]
    if ":" in head:
        doc, rest = target.split(":", 1)
        doc = doc.strip()
        target = rest.strip()
    local = None
    if "#" in target:
        target, local = target.split("#", 1)
        local = local.strip() or None
    return {"t": "ref", "key": target.strip(), "local": local, "doc": doc, "label": label, "raw": raw}


def parse(text: str, problems: list | None = None, _depth: int = 0) -> list:
    if problems is None:
        problems = []
    out: list = []
    i = 0
    n = len(text)
    buf = ""
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n and not text[i + 1].isalnum() and text[i + 1] != "\n":
            buf += text[i + 1]
            i += 2
            continue
        if c == "\n":
            _push_text(out, buf)
            buf = ""
            out.append({"t": "br"})
            i += 1
            continue
        if c == "`":
            m = re.match(r"`+", text[i:])
            ticks = m.group(0)
            end = text.find(ticks, i + len(ticks))
            if end == -1:
                buf += ticks
                i += len(ticks)
                continue
            _push_text(out, buf)
            buf = ""
            code = text[i + len(ticks):end]
            if code.startswith(" ") and code.endswith(" ") and code.strip():
                code = code[1:-1]
            out.append({"t": "code", "v": code})
            i = end + len(ticks)
            continue
        if text.startswith("[[", i):
            end = text.find("]]", i + 2)
            if end == -1:
                problems.append(Problem("warning", "inline.ref_unclosed", "[[ が ]] で閉じられていません"))
                buf += "[["
                i += 2
                continue
            _push_text(out, buf)
            buf = ""
            raw = text[i + 2:end]
            ref = parse_ref(raw)
            if not ref["key"]:
                problems.append(Problem("error", "inline.ref_empty", f"参照 [[{raw}]] にキーがありません"))
            out.append(ref)
            i = end + 2
            continue
        if text.startswith("**", i) and _depth == 0:
            end = text.find("**", i + 2)
            if end == -1 or end == i + 2:
                buf += "**"
                i += 2
                continue
            _push_text(out, buf)
            buf = ""
            out.append({"t": "strong", "c": parse(text[i + 2:end], problems, _depth + 1)})
            i = end + 2
            continue
        if c == "[" and _depth < 2:
            m = re.match(r"\[([^\[\]]*)\]\(([^()\s]*)\)", text[i:])
            if m:
                _push_text(out, buf)
                buf = ""
                href = m.group(2)
                if not is_safe_href(href):
                    problems.append(Problem("error", "inline.unsafe_link",
                                            f"このリンク先は使えません: {href}（http, https, mailto, 相対パスのみ。// で始まるリンクは https: を付けてください）"))
                    out.append({"t": "text", "v": m.group(1)})
                else:
                    out.append({"t": "link", "href": href, "c": parse(m.group(1), problems, 2)})
                i += m.end()
                continue
        buf += c
        i += 1
    _push_text(out, buf)
    if _depth == 0:
        for line in text.split("\n"):
            if _BLOCK_LIKE.match(line):
                problems.append(Problem("warning", "inline.block_syntax",
                                        "本文に見出し・リスト・引用・コードブロックの記法は書けません（そのまま文字として表示されます）。"
                                        "list / code / note ブロックを使ってください"))
                break
    return out


def iter_refs(nodes: list):
    for nd in nodes:
        if nd["t"] == "ref":
            yield nd
        elif "c" in nd:
            yield from iter_refs(nd["c"])


def plain_text(nodes: list) -> str:
    parts = []
    for nd in nodes:
        t = nd["t"]
        if t in ("text", "code"):
            parts.append(nd["v"])
        elif t == "br":
            parts.append("\n")
        elif t == "ref":
            parts.append(nd.get("display") or nd.get("label") or nd["key"])
        else:
            parts.append(plain_text(nd.get("c", [])))
    return "".join(parts)


def key_problem(key: str) -> str | None:
    if not key:
        return "空です"
    if key != key.strip():
        return "前後に空白があります"
    if _KEY_BAD.search(key):
        return "[ ] | # と空白は使えません"
    if ":" in key:
        return ": は文書をまたぐ参照のために予約されています"
    return None
