"""検証で見つかったエラーと警告の入れ物。"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Iterable

ERROR = "error"
WARNING = "warning"

LAYER_NAMES = {
    1: "YAML構文",
    2: "SDF構造",
    3: "フォーマット",
    4: "参照",
    5: "図",
}


def path_to_str(path: Iterable[Any]) -> str:
    """('blocks', 2, 'rows', 1) -> 'blocks[2].rows[1]'"""
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += ("." if out else "") + str(part)
    return out


@dataclass
class Issue:
    severity: str
    layer: int
    rule: str
    message: str
    file: str | None = None
    path: str | None = None
    line: int | None = None
    column: int | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        return {k: v for k, v in d.items() if v is not None}

    def human(self) -> str:
        loc = self.file or "-"
        if self.line is not None:
            loc += f":{self.line}"
            if self.column is not None:
                loc += f":{self.column}"
        where = f" {self.path}:" if self.path else ""
        label = "エラー" if self.severity == ERROR else "警告"
        return f"{loc}: {label} [{self.rule}]{where} {self.message}"


@dataclass
class Issues:
    items: list[Issue] = field(default_factory=list)

    def add(self, severity: str, layer: int, rule: str, message: str, file: str | None = None,
            path: Any = None, line: int | None = None, column: int | None = None,
            positions: dict | None = None) -> Issue:
        if path is not None and not isinstance(path, str):
            path_t = tuple(path)
            if positions is not None and line is None:
                line, column = lookup_position(positions, path_t)
            path = path_to_str(path_t) or None
        issue = Issue(severity, layer, rule, message, file, path, line, column)
        self.items.append(issue)
        return issue

    def error(self, layer: int, rule: str, message: str, **kw) -> Issue:
        return self.add(ERROR, layer, rule, message, **kw)

    def warning(self, layer: int, rule: str, message: str, **kw) -> Issue:
        return self.add(WARNING, layer, rule, message, **kw)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.items if i.severity == ERROR]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.items if i.severity == WARNING]

    def has_errors(self, strict: bool = False) -> bool:
        return bool(self.errors) or (strict and bool(self.warnings))

    def file_has_errors(self, file: str) -> bool:
        return any(i.file == file and i.severity == ERROR for i in self.items)

    def sorted(self) -> list[Issue]:
        return sorted(self.items, key=lambda i: (i.file or "", i.line or 0, i.column or 0, i.layer, i.rule))


def lookup_position(positions: dict, path: tuple) -> tuple[int | None, int | None]:
    """もっとも深く一致する位置を返す（行・列は1始まり）。"""
    p = tuple(path)
    while True:
        if p in positions:
            return positions[p]
        if not p:
            return (None, None)
        p = p[:-1]
