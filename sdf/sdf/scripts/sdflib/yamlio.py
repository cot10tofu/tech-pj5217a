"""YAML の読み書き（検証の第1層）。

- YAML 1.2 として解釈する。
- アンカー、エイリアス、タグ（!foo や !!str など）は禁止する。
- 1ファイル1文書。重複キーはエラー。
- 値は素の Python 型（dict, list, str, int, float, bool, None）に変換し、
  各要素の位置（行・列、1始まり）を path タプルをキーに記録する。
"""
from __future__ import annotations

import datetime as _dt
import io
from typing import Any

from . import issues as _iss  # noqa: F401  (vendor パス設定のため sdflib を先に読む)
from ruamel.yaml import YAML
from ruamel.yaml import events as ev
from ruamel.yaml.error import MarkedYAMLError, YAMLError

LAYER = 1


def _new_yaml(typ: str = "rt") -> YAML:
    y = YAML(typ=typ, pure=True)
    y.version = (1, 2)
    y.allow_duplicate_keys = False
    return y


def _mark(m) -> tuple[int | None, int | None]:
    if m is None:
        return (None, None)
    return (m.line + 1, m.column + 1)


def _check_events(text: str, file: str, issues) -> bool:
    """イベント列を走査して禁止記法を探す。問題がなければ True。"""
    ok = True
    y = _new_yaml("rt")
    docs = 0
    try:
        for e in y.parse(io.StringIO(text)):
            if isinstance(e, ev.DocumentStartEvent):
                docs += 1
                if docs > 1:
                    line, col = _mark(e.start_mark)
                    issues.error(LAYER, "yaml.multiple_documents", "1つのファイルには1つの文書だけを書けます（--- で区切らない）",
                                 file=file, line=line, column=col)
                    ok = False
                if getattr(e, "tags", None):
                    line, col = _mark(e.start_mark)
                    issues.error(LAYER, "yaml.tag_directive", "%TAG ディレクティブは使えません", file=file, line=line, column=col)
                    ok = False
            if isinstance(e, ev.AliasEvent):
                line, col = _mark(e.start_mark)
                issues.error(LAYER, "yaml.alias", f"エイリアス（*{e.anchor}）は使えません。値を直接書いてください",
                             file=file, line=line, column=col)
                ok = False
                continue
            anchor = getattr(e, "anchor", None)
            if anchor is not None and isinstance(e, (ev.ScalarEvent, ev.MappingStartEvent, ev.SequenceStartEvent)):
                line, col = _mark(e.start_mark)
                issues.error(LAYER, "yaml.anchor", f"アンカー（&{anchor}）は使えません", file=file, line=line, column=col)
                ok = False
            tag = getattr(e, "tag", None)
            if tag is not None and isinstance(e, (ev.ScalarEvent, ev.MappingStartEvent, ev.SequenceStartEvent)):
                tag_s = str(getattr(tag, "value", tag))
                if tag_s.startswith("tag:yaml.org,2002:"):
                    tag_s = "!!" + tag_s[len("tag:yaml.org,2002:"):]
                line, col = _mark(e.start_mark)
                issues.error(LAYER, "yaml.tag", f"タグ（{tag_s}）は使えません", file=file, line=line, column=col)
                ok = False
    except MarkedYAMLError as exc:
        line, col = _mark(exc.problem_mark or exc.context_mark)
        issues.error(LAYER, "yaml.syntax", f"YAMLとして読めません: {exc.problem or exc}", file=file, line=line, column=col)
        return False
    except YAMLError as exc:
        issues.error(LAYER, "yaml.syntax", f"YAMLとして読めません: {exc}", file=file)
        return False
    return ok


def _plain(node: Any, path: tuple, positions: dict) -> Any:
    """ruamel の round-trip 型を素の型に変換しながら位置を記録する。"""
    if isinstance(node, dict):
        out = {}
        lc = getattr(node, "lc", None)
        for k, v in node.items():
            key = str(k) if not isinstance(k, str) else str(k)
            sub = path + (key,)
            if lc is not None:
                try:
                    kl, kc = lc.key(k)
                    positions[sub] = (kl + 1, kc + 1)
                except Exception:  # pragma: no cover
                    pass
            out[key] = _plain(v, sub, positions)
        return out
    if isinstance(node, list):
        out_l = []
        lc = getattr(node, "lc", None)
        for i, v in enumerate(node):
            sub = path + (i,)
            if lc is not None:
                try:
                    il, ic = lc.item(i)
                    positions[sub] = (il + 1, ic + 1)
                except Exception:  # pragma: no cover
                    pass
            out_l.append(_plain(v, sub, positions))
        return out_l
    if isinstance(node, bool) or node is None:
        return node
    if isinstance(node, str):
        return str(node)
    if isinstance(node, int):
        return int(node)
    if isinstance(node, float):
        return float(node)
    if isinstance(node, (_dt.datetime, _dt.date)):
        return node.isoformat()
    return str(node)


def load_text(text: str, file: str, issues) -> tuple[Any, dict] | tuple[None, None]:
    """YAML テキストを検証つきで読む。第1層でエラーなら (None, None)。"""
    if text.startswith("\ufeff"):
        text = text[1:]
    if not _check_events(text, file, issues):
        return None, None
    y = _new_yaml("rt")
    try:
        data = y.load(text)
    except MarkedYAMLError as exc:
        line, col = _mark(exc.problem_mark or exc.context_mark)
        rule = "yaml.duplicate_key" if "duplicate" in str(exc).lower() else "yaml.syntax"
        msg = "同じキーが重複しています" if rule == "yaml.duplicate_key" else f"YAMLとして読めません: {exc.problem or exc}"
        issues.error(LAYER, rule, msg, file=file, line=line, column=col)
        return None, None
    except YAMLError as exc:
        issues.error(LAYER, "yaml.syntax", f"YAMLとして読めません: {exc}", file=file)
        return None, None
    positions: dict = {(): (1, 1)}
    return _plain(data, (), positions), positions


def load_file(abs_path: str, file: str, issues) -> tuple[Any, dict] | tuple[None, None]:
    try:
        with open(abs_path, encoding="utf-8") as fh:
            text = fh.read()
    except UnicodeDecodeError:
        issues.error(LAYER, "yaml.encoding", "UTF-8 で読めません", file=file)
        return None, None
    except OSError as exc:
        issues.error(LAYER, "yaml.unreadable", f"ファイルを読めません: {exc.strerror}", file=file)
        return None, None
    return load_text(text, file, issues)


# ---- 書き込み（new / init / diagram commit で使う。コメントは保持） ----

def load_rt(abs_path: str):
    y = _new_yaml("rt")
    y.preserve_quotes = True
    with open(abs_path, encoding="utf-8") as fh:
        return y.load(fh)


def dump_rt(data, abs_path: str) -> None:
    y = _new_yaml("rt")
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 4096
    buf = io.StringIO()
    y.dump(data, buf)
    text = buf.getvalue()
    # version 指定のため出力される %YAML 1.2 と --- を取り除く
    lines = text.splitlines(keepends=True)
    while lines and (lines[0].startswith("%YAML") or lines[0].strip() == "---"):
        lines.pop(0)
    with open(abs_path, "w", encoding="utf-8") as fh:
        fh.write("".join(lines))


def dumps_plain(data) -> str:
    y = _new_yaml("rt")
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 4096
    buf = io.StringIO()
    y.dump(data, buf)
    lines = buf.getvalue().splitlines(keepends=True)
    while lines and (lines[0].startswith("%YAML") or lines[0].strip() == "---"):
        lines.pop(0)
    return "".join(lines)
