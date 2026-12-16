"""SDF 自身の JSON Schema（第2層）と、fastjsonschema のエラー変換。"""
from __future__ import annotations

import re
from typing import Any

from . import issues as _iss  # noqa: F401
import fastjsonschema

BASIC_BLOCK_TYPES = ("text", "list", "table", "diagram", "code", "note")
LOCAL_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]*$"
DIAGRAM_LANGS = ("mermaid",)

_name = {"type": "string", "pattern": LOCAL_NAME_PATTERN}
_inline = {"type": "string"}
_cell = {"type": ["string", "number", "boolean", "null"]}

ENTRY_SCHEMA: dict = {
    "type": "object",
    "required": ["file"],
    "properties": {
        "file": {"type": "string", "minLength": 1},
        "children": {
            "oneOf": [
                {"type": "string", "minLength": 1},
                {"type": "array", "items": {"$ref": "#/definitions/entry"}},
            ]
        },
    },
    "additionalProperties": False,
}

ROOT_MANIFEST_SCHEMA: dict = {
    "type": "object",
    "required": ["document", "children"],
    "properties": {
        "document": {
            "type": "object",
            "required": ["title"],
            "properties": {
                "title": {"type": "string", "minLength": 1},
                "format": {"type": "string", "pattern": r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$"},
                "id": {"type": "string", "pattern": r"^[A-Za-z0-9_.-]+$"},
                "lang": {"type": "string"},
                "version": {"type": ["string", "number"]},
            },
            "additionalProperties": False,
        },
        "children": {"type": "array", "items": {"$ref": "#/definitions/entry"}},
    },
    "additionalProperties": False,
    "definitions": {"entry": ENTRY_SCHEMA},
}

SUB_MANIFEST_SCHEMA: dict = {
    "type": "object",
    "required": ["children"],
    "properties": {"children": {"type": "array", "items": {"$ref": "#/definitions/entry"}}},
    "additionalProperties": False,
    "definitions": {"entry": ENTRY_SCHEMA},
}

# ノードの外枠。title と blocks 以外のフィールドはフォーマットのもの（第3層で検証）。
NODE_SCHEMA: dict = {
    "type": "object",
    "required": ["title"],
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "blocks": {"type": "array", "items": {"type": "object", "required": ["type"],
                                              "properties": {"type": {"type": "string", "minLength": 1}}}},
    },
}

_list_item = {
    "oneOf": [
        _inline,
        {
            "type": "object",
            "required": ["body"],
            "properties": {"body": _inline, "items": {"type": "array", "items": {"$ref": "#/definitions/item"}}},
            "additionalProperties": False,
        },
    ]
}

BLOCK_SCHEMAS: dict[str, dict] = {
    "text": {
        "type": "object", "required": ["type", "body"],
        "properties": {"type": {"const": "text"}, "name": _name, "body": _inline},
        "additionalProperties": False,
    },
    "list": {
        "type": "object", "required": ["type", "items"],
        "properties": {
            "type": {"const": "list"}, "name": _name, "ordered": {"type": "boolean"},
            "items": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/item"}},
        },
        "additionalProperties": False,
        "definitions": {"item": _list_item},
    },
    "table": {
        "type": "object", "required": ["type", "columns", "rows"],
        "properties": {
            "type": {"const": "table"}, "name": _name, "caption": _inline,
            "columns": {"type": "array", "minItems": 1, "items": _inline},
            "rows": {"type": "array", "items": {"type": "array", "items": _cell}},
        },
        "additionalProperties": False,
    },
    "diagram": {
        "type": "object", "required": ["type", "name", "source"],
        "properties": {
            "type": {"const": "diagram"}, "name": _name, "caption": _inline,
            "lang": {"enum": list(DIAGRAM_LANGS)},
            "source": {"type": "string", "minLength": 1},
        },
        "additionalProperties": False,
    },
    "code": {
        "type": "object", "required": ["type", "body"],
        "properties": {
            "type": {"const": "code"}, "name": _name, "caption": _inline,
            "lang": {"type": "string", "pattern": r"^[A-Za-z0-9_+.#-]*$"},
            "body": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "note": {
        "type": "object", "required": ["type", "body"],
        "properties": {
            "type": {"const": "note"}, "name": _name,
            "level": {"enum": ["info", "warning", "danger"]}, "body": _inline,
        },
        "additionalProperties": False,
    },
}

CONFIG_SCHEMA: dict = {
    "type": "object",
    "required": ["sdf_version"],
    "properties": {
        "sdf_version": {"const": 1},
        "root": {"type": "string"},
        "formats_dir": {"type": "string"},
        "output_dir": {"type": "string"},
        "diagrams_dir": {"type": "string"},
        "theme": {"type": ["string", "null"]},
        "svg_rules_override": {"type": ["string", "null"]},
        "diagram_model": {"type": ["string", "null"]},
        "ignore": {"type": "array", "items": {"type": "string"}},
        "mermaid_cdn": {
            "type": "object",
            "required": ["url", "integrity"],
            "properties": {"url": {"type": "string", "pattern": "^https://"}, "integrity": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}

_cache: dict[int, Any] = {}


def compile_schema(schema: dict):
    key = id(schema)
    if key not in _cache:
        _cache[key] = fastjsonschema.compile(schema)
    return _cache[key]


def _convert_path(raw: list, data: Any) -> tuple:
    parts = list(raw[1:]) if raw and raw[0] == "data" else list(raw)
    out: list = []
    cur = data
    for p in parts:
        if isinstance(cur, list):
            try:
                idx = int(p)
            except (TypeError, ValueError):
                out.append(p)
                cur = None
                continue
            out.append(idx)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            out.append(p)
            cur = cur.get(p) if isinstance(cur, dict) else None
    return tuple(out)


_TYPE_JA = {"string": "文字列", "array": "配列", "object": "マッピング", "number": "数値",
            "integer": "整数", "boolean": "真偽値", "null": "null"}


def _ja_message(exc) -> str:
    rule = exc.rule
    msg = exc.message
    d = exc.rule_definition
    if rule == "required":
        m = re.search(r"must contain \[(.*)\] properties", msg)
        names = m.group(1).replace("'", "") if m else d
        return f"必須のフィールドがありません: {names}"
    if rule == "type":
        t = d if isinstance(d, list) else [d]
        return "型が違います（" + "・".join(_TYPE_JA.get(x, str(x)) for x in t) + "にしてください）"
    if rule == "additionalProperties":
        m = re.search(r"must not contain \{(.*)\} properties", msg)
        names = m.group(1).replace("'", "") if m else ""
        return f"使えないフィールドがあります: {names}"
    if rule == "enum":
        return "値は次のいずれかにしてください: " + ", ".join(str(x) for x in d)
    if rule == "const":
        return f"値は {d!r} にしてください"
    if rule == "pattern":
        return f"形式が違います（パターン {d}）"
    if rule == "minLength":
        return "空にはできません" if d == 1 else f"{d}文字以上にしてください"
    if rule == "minItems":
        return "1つ以上必要です" if d == 1 else f"{d}個以上必要です"
    if rule == "oneOf":
        return "どの書き方にも当てはまりません"
    return re.sub(r"^data(\.|\[)?", "", msg)


def _value_at(data: Any, path: tuple) -> Any:
    cur = data
    for p in path:
        try:
            cur = cur[p]
        except (KeyError, IndexError, TypeError):
            return None
    return cur


def validate(schema: dict, data: Any, *, issues, layer: int, file: str, base_path: tuple = (),
             positions: dict | None = None, rule_prefix: str = "schema", compiled=None) -> bool:
    """スキーマ検証。最初のエラー1件を issues に追加して False を返す。"""
    fn = compiled or compile_schema(schema)
    try:
        fn(data)
        return True
    except fastjsonschema.JsonSchemaValueException as exc:
        rel = _convert_path(exc.path or [], data)
        msg = _ja_message(exc)
        val = _value_at(data, rel)
        if exc.rule in ("oneOf", "type") and isinstance(val, dict) and len(val) == 1:
            k = next(iter(val))
            msg += f"（「{k}: …」がキーと値として解釈されています。文字列なら全体を引用符で囲んでください）"
        issues.error(layer, f"{rule_prefix}.{exc.rule}", msg, file=file,
                     path=base_path + rel, positions=positions)
        return False
