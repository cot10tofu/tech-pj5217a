"""Mermaid ソースからラベル文字列を取り出す（ラベルの存在チェック用）。

完全な構文解析はしない。図の種類ごとに、画面に表示される文字を拾う。
対応していない種類の図は None を返し、ラベルの存在チェックを省く。
"""
from __future__ import annotations

import html
import re

KNOWN_TYPES = {
    "flowchart", "graph", "sequenceDiagram", "classDiagram", "classDiagram-v2", "stateDiagram",
    "stateDiagram-v2", "erDiagram", "journey", "gantt", "pie", "quadrantChart", "requirementDiagram",
    "gitGraph", "C4Context", "C4Container", "C4Component", "C4Dynamic", "C4Deployment", "mindmap",
    "timeline", "zenuml", "sankey-beta", "sankey", "xychart-beta", "xychart", "block-beta", "block",
    "packet-beta", "packet", "kanban", "architecture-beta", "architecture", "radar-beta", "treemap-beta",
}


def strip_preamble(source: str) -> list[str]:
    lines = source.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and lines[i].strip() == "---":  # フロントマター
        j = i + 1
        while j < len(lines) and lines[j].strip() != "---":
            j += 1
        i = j + 1
    for line in lines[i:]:
        s = line.strip()
        if s.startswith("%%"):
            continue
        out.append(line)
    return out


def diagram_type(source: str) -> str | None:
    for line in strip_preamble(source):
        s = line.strip()
        if s:
            return s.split()[0].rstrip(":;")
    return None


def clean_label(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        s = s[1:-1]
    if len(s) >= 2 and s[0] == s[-1] == "`":
        s = s[1:-1]
    s = re.sub(r"#(\d+);", lambda m: chr(int(m.group(1))), s)
    s = re.sub(r"#([a-zA-Z]+);", lambda m: html.unescape("&" + m.group(1) + ";"), s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"</?[a-zA-Z][^>]*>", "", s)
    s = re.sub(r"\*\*|__", "", s)
    s = html.unescape(s)
    return s.strip()


def normalize(s: str) -> str:
    return re.sub(r"\s+", "", s)


# ---------------------------------------------------------------- flowchart
_ID = r"[A-Za-z0-9_\u0080-\uffff][A-Za-z0-9_.\-\u0080-\uffff]*"
_OPEN = "[({>"
_CLOSE = ")]}"
_ARROW = re.compile(r"\s*(?:[<xo]?(?:-{2,}|={2,}|-\.+-?)[>xo]?|~{3,})\s*")
_PIPE_LABEL = re.compile(r"\|([^|]*)\|")
_INLINE_EDGE = re.compile(r"(?<![-=.<])(--|==|-\.)\s+([^\s>|\-=.][^|]*?)\s+(-{2,}>|-{3,}|={2,}>|={3,}|\.->|\.-)")
_SKIP_FLOW = ("classDef ", "class ", "style ", "linkStyle ", "click ", "direction ")


def _parse_flow_node(seg: str, nodes: dict, order: list):
    seg = seg.strip()
    if not seg:
        return
    seg = re.sub(r":::[A-Za-z0-9_-]+$", "", seg).strip()
    m = re.match(_ID, seg)
    if not m:
        return
    nid = m.group(0)
    rest = seg[m.end():].strip()
    label = None
    if rest.startswith("@{"):
        lm = re.search(r"label\s*:\s*\"([^\"]*)\"|label\s*:\s*([^,}]+)", rest)
        if lm:
            label = lm.group(1) if lm.group(1) is not None else lm.group(2)
    elif rest and rest[0] in _OPEN:
        j = 0
        while j < len(rest) and rest[j] in _OPEN + "/\\":
            j += 1
        body = rest[j:]
        if body.startswith('"'):
            k = body.find('"', 1)
            label = body[1:k] if k > 0 else body[1:]
        else:
            k = min([body.find(c) for c in _CLOSE if body.find(c) >= 0] or [len(body)])
            label = body[:k].rstrip("/\\")
    if nid not in nodes:
        order.append(nid)
        nodes[nid] = None
    if label is not None:
        nodes[nid] = label


def _flowchart(lines: list[str]) -> list[str]:
    nodes: dict = {}
    order: list = []
    labels: list[str] = []
    for raw in lines[1:]:
        for stmt in raw.split(";"):
            s = stmt.strip()
            if not s or s == "end" or s.startswith(_SKIP_FLOW):
                continue
            if s.startswith("subgraph"):
                rest = s[len("subgraph"):].strip()
                m = re.match(r"(" + _ID + r")\s*\[(.*)\]\s*$", rest)
                labels.append(clean_label(m.group(2)) if m else clean_label(rest))
                continue
            for m in _PIPE_LABEL.finditer(s):
                labels.append(clean_label(m.group(1)))
            s = _PIPE_LABEL.sub(" ", s)
            for m in _INLINE_EDGE.finditer(s):
                labels.append(clean_label(m.group(2)))
            s = _INLINE_EDGE.sub(lambda m: " " + m.group(3) + " ", s)
            s = re.sub(r"\b[A-Za-z0-9_]+@(?=[-=.~<])", "", s)  # エッジID e1@-->
            for seg in _ARROW.split(s):
                for part in seg.split("&"):
                    _parse_flow_node(part, nodes, order)
    for nid in order:
        lab = nodes[nid]
        labels.append(clean_label(lab) if lab is not None else nid)
    return labels


# ---------------------------------------------------------------- sequence
_SEQ_MSG = re.compile(r"^(.+?)\s*(<<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))\s*[+-]?\s*(.+?)\s*:(.*)$")


def _sequence(lines: list[str]) -> list[str]:
    parts: dict = {}
    order: list = []
    labels: list[str] = []

    def add_part(pid: str, label: str | None = None):
        pid = pid.strip()
        if pid not in parts:
            order.append(pid)
            parts[pid] = None
        if label is not None:
            parts[pid] = label

    for raw in lines[1:]:
        s = raw.strip()
        if not s or s in ("end", "autonumber") or s.startswith(("activate ", "deactivate ", "autonumber ")):
            continue
        m = re.match(r"^(participant|actor)\s+(.+?)(?:\s+as\s+(.+))?$", s)
        if m:
            pid = re.sub(r"@\{.*\}$", "", m.group(2)).strip()
            add_part(pid, m.group(3))
            continue
        m = re.match(r"^(create|destroy)\s+(participant|actor)?\s*(.+)$", s)
        if m:
            continue
        m = re.match(r"^[Nn]ote\s+(left of|right of|over)\s+([^:]+):(.*)$", s)
        if m:
            labels.append(clean_label(m.group(3)))
            continue
        m = re.match(r"^(loop|alt|else|opt|par|and|critical|option|break)\b(.*)$", s)
        if m:
            if m.group(2).strip():
                labels.append(clean_label(m.group(2)))
            continue
        if s.startswith(("rect ", "rect\t")):
            continue
        m = re.match(r"^box\s+(.*)$", s)
        if m:
            t = re.sub(r"^(rgb\([^)]*\)|rgba\([^)]*\)|#[0-9a-fA-F]+|transparent|[a-zA-Z]+(?=\s))\s*", "", m.group(1))
            if t.strip():
                labels.append(clean_label(t))
            continue
        m = re.match(r"^title\s*:?\s*(.*)$", s)
        if m:
            labels.append(clean_label(m.group(1)))
            continue
        m = _SEQ_MSG.match(s)
        if m:
            add_part(m.group(1))
            add_part(m.group(3))
            if m.group(4).strip():
                labels.append(clean_label(m.group(4)))
    return [clean_label(parts[p]) if parts[p] is not None else p for p in order] + labels


# ---------------------------------------------------------------- state
def _state(lines: list[str]) -> list[str]:
    states: dict = {}
    order: list = []
    labels: list[str] = []
    in_note = False

    def add(sid: str, label: str | None = None):
        sid = sid.strip()
        if not sid or sid == "[*]":
            return
        sid = re.sub(r"<<\w+>>", "", sid).strip()
        if sid not in states:
            order.append(sid)
            states[sid] = None
        if label is not None:
            states[sid] = label

    for raw in lines[1:]:
        s = raw.strip()
        if in_note:
            if s == "end note":
                in_note = False
            elif s:
                labels.append(clean_label(s))
            continue
        if not s or s in ("}", "--") or s.startswith(("direction ", "classDef ", "class ", "style ")):
            continue
        m = re.match(r"^note\s+(left of|right of)\s+(\S+)\s*(?::(.*))?$", s)
        if m:
            if m.group(3) is not None:
                labels.append(clean_label(m.group(3)))
            else:
                in_note = True
            continue
        m = re.match(r'^state\s+"([^"]*)"\s+as\s+(\S+)', s)
        if m:
            add(m.group(2).rstrip("{").strip(), m.group(1))
            continue
        m = re.match(r"^state\s+(\S+)", s)
        if m:
            add(m.group(1).rstrip("{"))
            continue
        m = re.match(r"^(.+?)\s*-->\s*(.+?)(?:\s*:\s*(.*))?$", s)
        if m:
            add(m.group(1))
            add(m.group(2))
            if m.group(3):
                labels.append(clean_label(m.group(3)))
            continue
        m = re.match(r"^([^:\s]+)\s*:\s*(.+)$", s)
        if m:
            add(m.group(1))
            labels.append(clean_label(m.group(2)))
            continue
        add(s)
    return [clean_label(states[x]) if states[x] is not None else x for x in order] + labels


# ---------------------------------------------------------------- 他の種類
def _er(lines: list[str]) -> list[str]:
    out: list[str] = []
    depth = 0
    for raw in lines[1:]:
        s = raw.strip()
        if not s:
            continue
        if depth:
            if s.startswith("}"):
                depth = 0
            continue
        m = re.match(r'^([\w\-]+)(?:\["([^"]*)"\])?\s*\{', s)
        if m:
            out.append(m.group(2) or m.group(1))
            depth = 1 if not s.endswith("}") else 0
            continue
        m = re.match(r'^([\w\-]+)\s+\S*(?:--|\.\.)\S*\s+([\w\-]+)\s*:\s*(.+)$', s)
        if m:
            out += [m.group(1), m.group(2), clean_label(m.group(3))]
            continue
        m = re.match(r'^([\w\-]+)(?:\["([^"]*)"\])?$', s)
        if m:
            out.append(m.group(2) or m.group(1))
    return out


def _class(lines: list[str]) -> list[str]:
    out: list[str] = []
    for raw in lines[1:]:
        s = raw.strip()
        m = re.match(r'^class\s+([\w\-]+)(?:\["([^"]*)"\])?', s)
        if m:
            out.append(m.group(2) or m.group(1))
            continue
        m = re.match(r'^([\w\-]+)\s*(?:"[^"]*"\s*)?(?:<\|--|\*--|o--|-->|--|\.\.>|\.\.\|>|\.\.|--\|>|--\*|--o)\s*(?:"[^"]*"\s*)?([\w\-]+)\s*(?::\s*(.+))?$', s)
        if m:
            out += [m.group(1), m.group(2)]
            if m.group(3):
                out.append(clean_label(m.group(3)))
    return out


def _pie(lines: list[str]) -> list[str]:
    out = []
    head = lines[0].strip()
    m = re.match(r"^pie(?:\s+showData)?\s+title\s+(.+)$", head)
    if m:
        out.append(clean_label(m.group(1)))
    for raw in lines[1:]:
        s = raw.strip()
        m = re.match(r'^"([^"]+)"\s*:', s)
        if m:
            out.append(clean_label(m.group(1)))
        m = re.match(r"^title\s+(.+)$", s)
        if m:
            out.append(clean_label(m.group(1)))
    return out


def _gantt(lines: list[str]) -> list[str]:
    out = []
    for raw in lines[1:]:
        s = raw.strip()
        if not s or s.startswith(("dateFormat", "axisFormat", "excludes", "includes", "todayMarker", "tickInterval", "weekday")):
            continue
        m = re.match(r"^(title|section)\s+(.+)$", s)
        if m:
            out.append(clean_label(m.group(2)))
            continue
        m = re.match(r"^([^:]+):", s)
        if m:
            out.append(clean_label(m.group(1)))
    return out


def _journey(lines: list[str]) -> list[str]:
    out = []
    for raw in lines[1:]:
        s = raw.strip()
        m = re.match(r"^(title|section)\s+(.+)$", s)
        if m:
            out.append(clean_label(m.group(2)))
            continue
        m = re.match(r"^([^:]+):", s)
        if m:
            out.append(clean_label(m.group(1)))
    return out


def _mindmap(lines: list[str]) -> list[str]:
    out = []
    for raw in lines[1:]:
        s = raw.strip()
        if not s or s.startswith("::icon") or s.startswith(":::"):
            continue
        s = re.sub(r":::.*$", "", s).strip()
        m = re.match(r"^[\w\-]*\s*(\(\(|\)\)|\(\-|\{\{|\(|\[|\))(.*?)(\)\)|\(\(|-\)|\}\}|\)|\]|\()$", s)
        out.append(clean_label(m.group(2) if m else s))
    return out


def _timeline(lines: list[str]) -> list[str]:
    out = []
    for raw in lines[1:]:
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^(title|section)\s+(.+)$", s)
        if m:
            out.append(clean_label(m.group(2)))
            continue
        for part in s.split(":"):
            if part.strip():
                out.append(clean_label(part))
    return out


_HANDLERS = {
    "flowchart": _flowchart, "graph": _flowchart,
    "sequenceDiagram": _sequence,
    "stateDiagram": _state, "stateDiagram-v2": _state,
    "erDiagram": _er,
    "classDiagram": _class, "classDiagram-v2": _class,
    "pie": _pie, "gantt": _gantt, "journey": _journey, "mindmap": _mindmap, "timeline": _timeline,
}


def extract_labels(source: str) -> tuple[str | None, list[str] | None]:
    """(図の種類, ラベルの一覧)。ラベルを取り出せない種類なら一覧は None。"""
    lines = [ln for ln in strip_preamble(source) if ln.strip()]
    if not lines:
        return None, None
    dtype = lines[0].strip().split()[0].rstrip(":;")
    h = _HANDLERS.get(dtype)
    if h is None:
        return dtype, None
    seen = []
    for lab in h(lines):
        lab = lab.strip()
        if lab and lab not in seen:
            seen.append(lab)
    return dtype, seen
