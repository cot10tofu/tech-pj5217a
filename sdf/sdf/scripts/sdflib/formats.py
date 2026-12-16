"""フォーマット（formats/<名前>/<版>/format.yaml）の読み込み、独自ブロックの展開、
参照型フィールドの探索。"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from . import schemas, yamlio
from .issues import Issues

LAYER = 3
REF_KEYWORD = "x-sdf-ref"

FORMAT_FILE_SCHEMA: dict = {
    "type": "object",
    "required": ["name", "version"],
    "properties": {
        "name": {"type": "string"},
        "version": {"type": "string"},
        "title": {"type": "string"},
        "description": {"type": "string"},
        "reference_keys": {
            "type": "array",
            "items": {"type": "object", "required": ["field"],
                      "properties": {"field": {"type": "string", "minLength": 1}}, "additionalProperties": False},
        },
        "node_schema": {"type": "string"},
        "display_fields": {
            "type": "array",
            "items": {"type": "object", "required": ["field"],
                      "properties": {"field": {"type": "string"}, "label": {"type": "string"}},
                      "additionalProperties": False},
        },
        "blocks": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "required": ["schema", "expand"],
                "properties": {
                    "schema": {"type": "string"},
                    "expand": {"type": "string"},
                    "templates": {
                        "type": "object",
                        "properties": {"html": {"type": "string"}, "markdown": {"type": "string"}},
                        "additionalProperties": False,
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}


@dataclass
class CustomBlock:
    name: str
    schema: dict
    expand: Any
    templates: dict = field(default_factory=dict)  # {"html": str, "markdown": str}


@dataclass
class Format:
    ident: str
    dir_rel: str
    title: str
    reference_fields: list[str] = field(default_factory=list)
    node_schema: dict | None = None
    display_fields: list[dict] = field(default_factory=list)
    blocks: dict[str, CustomBlock] = field(default_factory=dict)


def _load_data_file(project, rel: str, issues: Issues) -> Any:
    abs_p = project.abs(rel)
    if not os.path.isfile(abs_p):
        issues.error(LAYER, "format.file_missing", f"フォーマットのファイルがありません: {rel}", file=rel)
        return None
    if rel.endswith(".json"):
        try:
            with open(abs_p, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError) as exc:
            issues.error(LAYER, "format.json_invalid", f"JSONとして読めません: {exc}", file=rel)
            return None
    data, _ = yamlio.load_file(abs_p, rel, issues)
    return data


def load_format(project, ident: str, issues: Issues) -> Format | None:
    dir_rel = f"{project.formats_dir}/{ident}"
    fmt_rel = f"{dir_rel}/format.yaml"
    if not os.path.isfile(project.abs(fmt_rel)):
        issues.error(LAYER, "format.not_found", f"フォーマット {ident} が見つかりません（{fmt_rel}）",
                     file=project.root_manifest, path=("document", "format"))
        return None
    data, pos = yamlio.load_file(project.abs(fmt_rel), fmt_rel, issues)
    if data is None:
        return None
    if not schemas.validate(FORMAT_FILE_SCHEMA, data, issues=issues, layer=LAYER, file=fmt_rel,
                            positions=pos, rule_prefix="format"):
        return None
    fmt = Format(ident=ident, dir_rel=dir_rel, title=data.get("title", ident))
    fmt.reference_fields = [r["field"] for r in data.get("reference_keys", [])]
    fmt.display_fields = data.get("display_fields", [])
    ok = True
    if data.get("node_schema"):
        rel = f"{dir_rel}/{data['node_schema']}"
        sch = _load_data_file(project, rel, issues)
        if sch is None or not _check_schema(sch, rel, issues):
            ok = False
        else:
            fmt.node_schema = sch
    for bname, bdef in (data.get("blocks") or {}).items():
        if bname in schemas.BASIC_BLOCK_TYPES:
            issues.error(LAYER, "format.block_name_reserved", f"独自ブロック名 {bname} は基本ブロックと同じです",
                         file=fmt_rel, path=("blocks", bname), positions=pos)
            ok = False
            continue
        s_rel = f"{dir_rel}/{bdef['schema']}"
        e_rel = f"{dir_rel}/{bdef['expand']}"
        sch = _load_data_file(project, s_rel, issues)
        exp = _load_data_file(project, e_rel, issues)
        if sch is None or exp is None or not _check_schema(sch, s_rel, issues):
            ok = False
            continue
        if not isinstance(exp, list):
            issues.error(LAYER, "format.expand_invalid", "展開ルールはブロックの配列にしてください", file=e_rel)
            ok = False
            continue
        tpls = {}
        for kind, t_rel0 in (bdef.get("templates") or {}).items():
            t_rel = f"{dir_rel}/{t_rel0}"
            try:
                with open(project.abs(t_rel), encoding="utf-8") as fh:
                    tpls[kind] = fh.read()
            except OSError:
                issues.error(LAYER, "format.file_missing", f"テンプレートがありません: {t_rel}", file=t_rel)
                ok = False
        fmt.blocks[bname] = CustomBlock(bname, sch, exp, tpls)
    return fmt if ok else None


def _check_schema(sch: Any, rel: str, issues: Issues) -> bool:
    if not isinstance(sch, dict):
        issues.error(LAYER, "format.schema_invalid", "JSON Schema はオブジェクトにしてください", file=rel)
        return False
    try:
        schemas.compile_schema(sch)
    except Exception as exc:  # fastjsonschema.JsonSchemaDefinitionException など
        issues.error(LAYER, "format.schema_invalid", f"JSON Schema として不正です: {exc}", file=rel)
        return False
    return True


# ---------------------------------------------------------------------------
# 参照型フィールドの探索（スキーマで "x-sdf-ref": true と宣言したもの）

def _resolve(schema: dict, root: dict) -> dict:
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < 20:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            return {}
        cur: Any = root
        for part in ref[2:].split("/"):
            cur = cur.get(part, {}) if isinstance(cur, dict) else {}
        schema = cur
        seen += 1
    return schema if isinstance(schema, dict) else {}


def find_ref_values(schema: dict | None, data: Any, path: tuple = (), root: dict | None = None):
    """(path, 値) を返す。値は文字列（または文字列の配列の要素）。"""
    if not schema:
        return
    root = root or schema
    s = _resolve(schema, root)
    if s.get(REF_KEYWORD):
        if isinstance(data, str):
            yield path, data
        elif isinstance(data, list):
            for i, v in enumerate(data):
                if isinstance(v, str):
                    yield path + (i,), v
        return
    for comb in ("allOf", "anyOf", "oneOf"):
        seen_paths = set()
        for sub in s.get(comb, []) or []:
            for p, v in find_ref_values(sub, data, path, root):
                if p not in seen_paths:
                    seen_paths.add(p)
                    yield p, v
    if isinstance(data, dict):
        props = s.get("properties", {}) or {}
        for k, v in data.items():
            if k in props:
                yield from find_ref_values(props[k], v, path + (k,), root)
            elif isinstance(s.get("additionalProperties"), dict):
                yield from find_ref_values(s["additionalProperties"], v, path + (k,), root)
    elif isinstance(data, list) and isinstance(s.get("items"), dict):
        for i, v in enumerate(data):
            yield from find_ref_values(s["items"], v, path + (i,), root)


# ---------------------------------------------------------------------------
# 展開ルール（独自ブロック -> 基本ブロック）
#
#   文字列中の {{パス}} を値で置き換える（パスはドット区切り、. は現在の要素、
#   $index は 0 始まりの番号、$number は 1 始まりの番号）。
#   文字列全体が {{パス}} だけなら値の型をそのまま使う。
#   {"$each": パス, "$do": テンプレート}   配列の各要素でテンプレートを評価する。
#   {"$if": パス, "$then": テンプレート, "$else": テンプレート}   値が空でなければ $then。
#   リストの要素として書いた $each / $if の結果は、そのリストに展開して並べる。

_PLACE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_MISSING = object()


class ExpandError(Exception):
    pass


def _lookup(scopes: list, path: str):
    if path == ".":
        return scopes[-1]
    for scope in reversed(scopes):
        cur = scope
        ok = True
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            else:
                ok = False
                break
        if ok:
            return cur
    return _MISSING


def _stringify(v) -> str:
    if v is _MISSING or v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _truthy(v) -> bool:
    return not (v is _MISSING or v is None or v is False or v == "" or v == [] or v == {})


def render_template(tpl: Any, scopes: list, escape=None) -> Any:
    if isinstance(tpl, str):
        m = _PLACE.fullmatch(tpl.strip()) if escape is None else None
        if m:
            v = _lookup(scopes, m.group(1))
            return "" if v is _MISSING else v
        esc = escape or (lambda s: s)
        return _PLACE.sub(lambda mm: esc(_stringify(_lookup(scopes, mm.group(1)))), tpl)
    if isinstance(tpl, list):
        out = []
        for item in tpl:
            if isinstance(item, dict) and ("$each" in item or "$if" in item):
                res = render_template(item, scopes, escape)
                if isinstance(res, list):
                    out.extend(res)
                elif res is not None:
                    out.append(res)
            else:
                out.append(render_template(item, scopes, escape))
        return out
    if isinstance(tpl, dict):
        if "$each" in tpl:
            seq = _lookup(scopes, str(tpl["$each"]))
            if seq is _MISSING or seq is None:
                return []
            if not isinstance(seq, list):
                raise ExpandError(f"$each の対象 {tpl['$each']} が配列ではありません")
            res = []
            for i, item in enumerate(seq):
                scope = item if isinstance(item, dict) else {}
                scope = dict(scope)
                scope["$index"] = i
                scope["$number"] = i + 1
                if not isinstance(item, dict):
                    scope["."] = item
                inner = scopes + [scope] if isinstance(item, dict) else scopes + [item]
                if not isinstance(item, dict):
                    inner = scopes + [{"$index": i, "$number": i + 1}, item]
                r = render_template(tpl.get("$do"), inner, escape)
                res.append(r)
            return res
        if "$if" in tpl:
            v = _lookup(scopes, str(tpl["$if"]))
            branch = tpl.get("$then") if _truthy(v) else tpl.get("$else")
            return None if branch is None else render_template(branch, scopes, escape)
        out_d = {}
        for k, v in tpl.items():
            if isinstance(v, dict) and "$if" in v:
                r = render_template(v, scopes, escape)
                if r is not None:
                    out_d[k] = r
            else:
                out_d[k] = render_template(v, scopes, escape)
        return out_d
    return tpl


def expand_block(cb: CustomBlock, block: dict) -> list:
    data = {k: v for k, v in block.items() if k not in ("type",)}
    res = render_template(cb.expand, [data])
    if not isinstance(res, list):
        raise ExpandError("展開結果がブロックの配列になりません")
    return [b for b in res if b is not None]


def custom_payload(block: dict) -> dict:
    """独自ブロックのスキーマ検証に渡す値（type と name は SDF が扱うので除く）。"""
    return {k: v for k, v in block.items() if k not in ("type", "name")}
