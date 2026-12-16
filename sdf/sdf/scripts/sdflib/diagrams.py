"""図（第5層）: SVG の安全性・ラベル・鮮度のチェック、ロックファイル、pending / commit。"""
from __future__ import annotations

import hashlib
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from . import mermaid, yamlio
from .config import REFERENCES_DIR
from .issues import Issues

LAYER = 5
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
STATUSES = ("auto", "reviewed", "fallback")

ALLOWED_ELEMENTS = {
    "svg", "g", "defs", "marker", "symbol", "use", "title", "desc",
    "rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "tspan",
}
ALLOWED_ATTRS = {
    "id", "class", "viewBox", "width", "height", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry",
    "d", "points", "transform", "dx", "dy", "text-anchor", "dominant-baseline", "role", "aria-label",
    "aria-labelledby", "aria-hidden", "markerWidth", "markerHeight", "refX", "refY", "orient", "markerUnits",
    "preserveAspectRatio", "href", "version", "lang", "xml:lang", "focusable", "pathLength",
}
# 色やフォントを直接書く属性（クラスを使うべきもの）
PRESENTATION_ATTRS = {
    "fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "opacity",
    "fill-opacity", "stroke-opacity", "font-family", "font-size", "font-weight", "font-style", "color",
    "stop-color", "letter-spacing",
}

# SVG で使えるクラス名（references/svg-rules.md と assets/theme.css と一致させる）
SVG_CLASSES = {
    "sdf-bg",
    "sdf-node", "sdf-node-start", "sdf-node-end", "sdf-node-decision", "sdf-node-data", "sdf-node-actor",
    "sdf-node-group", "sdf-node-note", "sdf-node-emph", "sdf-node-muted",
    "sdf-label", "sdf-label-sm", "sdf-label-edge", "sdf-label-title", "sdf-label-strong", "sdf-label-muted",
    "sdf-edge", "sdf-edge-dashed", "sdf-edge-thick", "sdf-edge-return",
    "sdf-lifeline", "sdf-activation", "sdf-arrowhead", "sdf-arrowhead-open", "sdf-dot",
}


def rules_path() -> str:
    return os.path.join(REFERENCES_DIR, "svg-rules.md")


def rules_version() -> str:
    try:
        with open(rules_path(), encoding="utf-8") as fh:
            head = fh.read(2000)
        m = re.search(r"^version:\s*([0-9][0-9.]*)\s*$", head, re.M)
        return m.group(1) if m else "0"
    except OSError:
        return "0"


def normalize_source(src: str) -> str:
    lines = [ln.rstrip() for ln in src.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def source_hash(src: str) -> str:
    return "sha256:" + hashlib.sha256(normalize_source(src).encode("utf-8")).hexdigest()


def file_stem(diagram_id: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", diagram_id).strip("_")[:80] or "diagram"
    return f"{base}.{hashlib.sha256(diagram_id.encode('utf-8')).hexdigest()[:8]}"


@dataclass
class DiagramInfo:
    id: str
    node: object
    block: dict
    stem: str
    hash: str
    svg_rel: str
    lock_rel: str
    staging_rel: str
    lock: dict | None
    svg_exists: bool

    @property
    def state(self) -> str:
        """ok / stale / pending / fallback"""
        if self.lock is None:
            return "pending"
        status = self.lock.get("status")
        fresh = self.lock.get("source_hash") == self.hash
        if status == "fallback":
            return "fallback" if fresh else "pending"
        if not self.svg_exists:
            return "pending"
        return "ok" if fresh else "stale"


LOCK_STATUSES = ("auto", "reviewed", "fallback")


def lock_problem(data: dict, diagram_id: str) -> str | None:
    """ロックは「この SVG はこのソースから確定した」という記録なので、形と対応を確かめる。"""
    if data.get("diagram") != diagram_id:
        return f"diagram が {data.get('diagram')!r} で、図 {diagram_id} と一致しません"
    if data.get("status") not in LOCK_STATUSES:
        return f"status は {', '.join(LOCK_STATUSES)} のどれかにしてください（{data.get('status')!r}）"
    if not isinstance(data.get("source_hash"), str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", data["source_hash"]):
        return "source_hash は sha256:（64桁の16進数）の形にしてください"
    return None


def collect(doc) -> list[DiagramInfo]:
    proj = doc.project
    ddir = proj.diagrams_dir
    out = []
    for node in doc.nodes:
        for b in node.blocks:
            if b["type"] != "diagram" or not b.get("name"):
                continue
            did = f"{node.key or node.rel}#{b['name']}"
            stem = file_stem(did)
            lock_rel = f"{ddir}/{stem}.lock.yaml"
            lock = None
            if os.path.isfile(proj.abs(lock_rel)):
                iss = Issues()
                data, _ = yamlio.load_file(proj.abs(lock_rel), lock_rel, iss)
                if isinstance(data, dict):
                    prob = lock_problem(data, did)
                    if prob:
                        doc.issues.error(5, "diagram.lock_invalid",
                                         f"ロックファイルの中身が正しくありません（{prob}）。図 {did} は SVG がないものとして扱います",
                                         file=lock_rel)
                    else:
                        lock = data
                else:
                    for i in iss.items:
                        doc.issues.items.append(i)
                    if not iss.items:
                        doc.issues.error(5, "diagram.lock_invalid", "ロックファイルの中身が正しくありません", file=lock_rel)
            svg_rel = f"{ddir}/{stem}.svg"
            out.append(DiagramInfo(did, node, b, stem, source_hash(b["source"]), svg_rel, lock_rel,
                                   f"{ddir}/staging/{stem}.svg", lock, os.path.isfile(proj.abs(svg_rel))))
    return out


# ---------------------------------------------------------------------------
# SVG のチェック

def _local(tag: str) -> tuple[str | None, str]:
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return None, tag


def _attr_local(name: str) -> str:
    ns, local = _local(name)
    if ns == XLINK_NS:
        return "xlink:" + local
    if ns == "http://www.w3.org/XML/1998/namespace":
        return "xml:" + local
    return local


def _iter_content(el):
    """<metadata> とその中身を除いて要素をたどる。

    <metadata> は描画されない。ファイルの保存先によっては来歴情報（C2PA など）が
    <metadata> として書き足されるため、中身は検査せず、HTML に埋め込むときに取り除く。
    """
    if _local(el.tag)[1] == "metadata" and _local(el.tag)[0] == SVG_NS:
        return
    yield el
    for ch in el:
        yield from _iter_content(ch)


def _strip_metadata(root) -> None:
    for parent in list(_iter_content(root)):
        for ch in list(parent):
            if _local(ch.tag) == (SVG_NS, "metadata"):
                parent.remove(ch)


def svg_text(root) -> str:
    parts = []
    for el in _iter_content(root):
        _, name = _local(el.tag)
        if name in ("text", "tspan"):
            if el.text:
                parts.append(el.text)
        if el.tail and _local(el.tag)[1] in ("tspan",):
            parts.append(el.tail)
    return "".join(parts)


def check_svg(text: str, source: str | None) -> list[tuple[str, str, str]]:
    """[(severity, rule, message)] を返す。source を渡すとラベルの存在も確かめる。"""
    probs: list[tuple[str, str, str]] = []
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        return [("error", "svg.doctype", "DOCTYPE や ENTITY は使えません")]
    if re.search(r"<\?(?!xml\s)", text):
        probs.append(("error", "svg.processing_instruction", "処理命令（<?...?>）は使えません"))
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return [("error", "svg.parse", f"SVG（XML）として読めません: {exc}")]
    ns, name = _local(root.tag)
    if name != "svg" or ns != SVG_NS:
        return [("error", "svg.root", f'ルート要素は xmlns="{SVG_NS}" の svg にしてください')]
    if "viewBox" not in root.attrib:
        probs.append(("error", "svg.viewbox_missing", "ルートの svg に viewBox がありません"))
    first = list(root)[:1]
    if not first or _local(first[0].tag)[1] != "title" or not (first[0].text or "").strip():
        probs.append(("error", "svg.title_missing", "ルートの svg の最初の子に、空でない <title> が必要です"))
    bad_classes: set = set()
    inline_style: set = set()
    for el in _iter_content(root):
        ens, ename = _local(el.tag)
        if ens != SVG_NS:
            probs.append(("error", "svg.element_forbidden", f"SVG 以外の名前空間の要素は使えません: {ename}"))
            continue
        if ename not in ALLOWED_ELEMENTS:
            probs.append(("error", "svg.element_forbidden", f"要素 <{ename}> は使えません"))
            continue
        for aname, aval in el.attrib.items():
            a = _attr_local(aname)
            low = a.lower()
            if low.startswith("on"):
                probs.append(("error", "svg.event_attribute", f"イベント属性 {a} は使えません（<{ename}>）"))
                continue
            if low == "style":
                probs.append(("error", "svg.style_attribute", f"style 属性は使えません。クラス名を使ってください（<{ename}>）"))
                continue
            if a in ("href", "xlink:href"):
                if not re.fullmatch(r"#[A-Za-z_][\w.-]*", aval.strip()):
                    probs.append(("error", "svg.external_ref", f"{a} は文書内の #id だけにしてください: {aval}"))
                continue
            if "url(" in aval.replace(" ", "").lower() and not re.fullmatch(r"\s*url\(\s*#[\w.-]+\s*\)\s*", aval):
                probs.append(("error", "svg.external_ref", f"{a} の url() は文書内の #id だけにしてください"))
                continue
            if re.search(r"javascript:|data:", aval, re.I):
                probs.append(("error", "svg.external_ref", f"{a} に javascript: や data: は使えません"))
                continue
            if a in ("marker-start", "marker-mid", "marker-end", "clip-path", "mask"):
                if a in ("marker-start", "marker-mid", "marker-end"):
                    continue
                probs.append(("error", "svg.attribute_forbidden", f"属性 {a} は使えません"))
                continue
            if a in PRESENTATION_ATTRS:
                inline_style.add(a)
                continue
            if a.startswith("data-") or a in ALLOWED_ATTRS or a.startswith("xmlns"):
                if a == "class":
                    for c in aval.split():
                        if c not in SVG_CLASSES:
                            bad_classes.add(c)
                continue
            probs.append(("error", "svg.attribute_forbidden", f"属性 {a} は使えません（<{ename}>）"))
    if inline_style:
        probs.append(("warning", "svg.inline_style",
                      "色や線・文字の属性を直接書いています（" + ", ".join(sorted(inline_style)) + "）。クラス名を使ってください"))
    if bad_classes:
        probs.append(("warning", "svg.class_unknown",
                      "SDF のクラス一覧にないクラス名です: " + ", ".join(sorted(bad_classes))))
    if source is not None:
        _dtype, labels = mermaid.extract_labels(source)
        if labels:
            haystack = mermaid.normalize(svg_text(root))
            missing = [lab for lab in labels if mermaid.normalize(lab) not in haystack]
            if missing:
                probs.append(("error", "svg.label_missing",
                              "Mermaid のラベルが SVG にありません: " + ", ".join(repr(m) for m in missing)))
        has_marks = any("data-node" in el.attrib for el in _iter_content(root))
        if labels and not has_marks:
            probs.append(("warning", "svg.marks_missing", "ノードに data-node 属性が付いていません"))
    return probs


# ---------------------------------------------------------------------------
# 第5層

def validate_layer5(doc, infos: list[DiagramInfo] | None = None) -> list[DiagramInfo]:
    iss = doc.issues
    proj = doc.project
    infos = infos if infos is not None else collect(doc)
    for info in infos:
        node, b = info.node, info.block
        bpath = tuple(b.get("src_path") or ())
        dtype = mermaid.diagram_type(b["source"])
        if dtype not in mermaid.KNOWN_TYPES:
            iss.warning(LAYER, "diagram.type_unknown", f"Mermaid の図の種類 {dtype!r} を認識できません",
                        file=node.rel, path=bpath, positions=node.positions)
        state = info.state
        if state == "pending":
            iss.warning(LAYER, "diagram.pending",
                        f"図 {info.id} の SVG がまだありません（diagram pending → SVG を書く → diagram commit）",
                        file=node.rel, path=bpath, positions=node.positions)
        elif state == "fallback":
            iss.warning(LAYER, "diagram.fallback", f"図 {info.id} は SVG に変換できず、Mermaid のソースを表示します",
                        file=node.rel, path=bpath, positions=node.positions)
        elif state == "stale":
            iss.warning(LAYER, "diagram.stale",
                        f"図 {info.id} の Mermaid ソースが変わっています。前回の SVG を使います（作り直してください）",
                        file=node.rel, path=bpath, positions=node.positions)
        if state in ("ok", "stale"):
            try:
                with open(proj.abs(info.svg_rel), encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError) as exc:
                iss.error(LAYER, "svg.unreadable", f"SVG を読めません: {exc}", file=info.svg_rel)
                continue
            for sev, rule, msg in check_svg(text, b["source"] if state == "ok" else None):
                if rule in ("svg.marks_missing",):
                    continue
                iss.add(sev, LAYER, rule, f"{msg}（図 {info.id}）", file=info.svg_rel)
    # どの図にも対応しないロックファイル・SVG
    ddir = proj.abs(proj.diagrams_dir)
    known = {i.stem for i in infos}
    if os.path.isdir(ddir):
        for fn in sorted(os.listdir(ddir)):
            stem = fn[:-len(".lock.yaml")] if fn.endswith(".lock.yaml") else fn[:-4] if fn.endswith(".svg") else None
            if stem and stem not in known:
                iss.warning(LAYER, "diagram.orphan_file",
                            f"どの図にも対応しないファイルです（キーや名前を変えた場合は削除してください）",
                            file=f"{proj.diagrams_dir}/{fn}")
    return infos


# ---------------------------------------------------------------------------
# commit

def write_lock(proj, info: DiagramInfo, status: str, model: str | None) -> None:
    os.makedirs(proj.abs(proj.diagrams_dir), exist_ok=True)
    data = {
        "diagram": info.id,
        "source_hash": info.hash,
        "rules_version": rules_version(),
        "model": model or "unknown",
        "status": status,
    }
    text = "".join(f"{k}: {_yaml_scalar(v)}\n" for k, v in data.items())
    with open(proj.abs(info.lock_rel), "w", encoding="utf-8") as fh:
        fh.write(text)


def _yaml_scalar(v: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_.:/#-]+", v) and not re.fullmatch(r"[0-9.]+|true|false|null|yes|no|on|off", v, re.I):
        return v
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def clean_svg(text: str) -> str:
    """<metadata> を取り除いた SVG を返す。commit で保存するときと、中間表現に入れるときに使う。"""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    root = ET.fromstring(text)
    if not any(_local(el.tag) == (SVG_NS, "metadata") for el in root.iter()):
        return text
    _strip_metadata(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def embed_svg(text: str, prefix: str) -> str:
    """HTML に埋め込むため、XML 宣言を外し、id を図ごとに一意にする。"""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    root = ET.fromstring(text)
    _strip_metadata(root)
    ids = {el.attrib["id"] for el in root.iter() if "id" in el.attrib}
    if ids:
        def fix(v: str) -> str:
            v = re.sub(r"url\(\s*#([\w.-]+)\s*\)", lambda m: f"url(#{prefix}-{m.group(1)})" if m.group(1) in ids else m.group(0), v)
            if v.startswith("#") and v[1:] in ids:
                v = f"#{prefix}-{v[1:]}"
            return v
        for el in root.iter():
            for k, v in list(el.attrib.items()):
                if k == "id" and v in ids:
                    el.attrib[k] = f"{prefix}-{v}"
                elif k in ("aria-labelledby",):
                    el.attrib[k] = " ".join(f"{prefix}-{x}" if x in ids else x for x in v.split())
                else:
                    el.attrib[k] = fix(v)
    root.attrib.setdefault("role", "img")
    return ET.tostring(root, encoding="unicode")
