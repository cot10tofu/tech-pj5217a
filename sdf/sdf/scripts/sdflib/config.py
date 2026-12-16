"""設定ファイル sdf.config.yaml の読み込みとプロジェクトの場所の特定。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from . import schemas, yamlio
from .issues import Issues

CONFIG_NAME = "sdf.config.yaml"
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS_DIR = os.path.join(SKILL_DIR, "assets")
REFERENCES_DIR = os.path.join(SKILL_DIR, "references")

# mermaid.js（HTMLの「Mermaidで描画」ボタン用）。バージョン固定、SRI付き。
# integrity は npm 公開版 mermaid@13.0.0 の dist/mermaid.min.js から計算した値。
DEFAULT_MERMAID_CDN = {
    "url": "https://cdn.jsdelivr.net/npm/mermaid@13.0.0/dist/mermaid.min.js",
    "integrity": "sha384-TxQHtmX41zT7+Usuq2Lc2q3Scx8O5jnvSSzQp9Gc4i6ikEsihcZ8gi3eLehP3b5F",
}

# SRI のハッシュ（sha256/384/512 と base64。空白区切りで複数可）。
SRI_RE = re.compile(r"^(sha256|sha384|sha512)-[A-Za-z0-9+/]+={0,2}( +(sha256|sha384|sha512)-[A-Za-z0-9+/]+={0,2})*$")

DEFAULTS = {
    "sdf_version": 1,
    "root": "sdf.yaml",
    "formats_dir": "formats",
    "output_dir": "build",
    "diagrams_dir": "diagrams",
    "theme": None,
    "svg_rules_override": None,
    "diagram_model": None,
    "ignore": [],
}


class ConfigError(Exception):
    pass


class PathOutsideProject(ValueError):
    """プロジェクトの外（シンボリックリンクの先を含む）を指すパス。"""

    def __init__(self, rel: str):
        super().__init__(f"パス {rel} はプロジェクトの外を指しています（シンボリックリンクの先も含めて、プロジェクト内にしてください）")
        self.rel = rel


FORMAT_IDENT_RE = r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$"


def _is_within(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


@dataclass
class Project:
    root_dir: str
    config: dict = field(default_factory=dict)

    def abs(self, rel: str, within: str | None = None) -> str:
        """プロジェクトからの相対パスを絶対パスにする。

        実パス（シンボリックリンクを解決した後）がプロジェクトの中、within を渡したときは
        そのディレクトリの中にあることを確かめ、外なら PathOutsideProject を投げる。
        ファイルを読む・書くときは必ずここを通す。
        """
        if os.path.isabs(rel) or rel.startswith(("\\", "/")):
            raise PathOutsideProject(rel)
        joined = os.path.normpath(os.path.join(self.root_dir, rel))
        real = os.path.realpath(joined)
        base = os.path.realpath(self.root_dir if within is None else os.path.join(self.root_dir, within))
        if not _is_within(real, os.path.realpath(self.root_dir)) or not _is_within(real, base):
            raise PathOutsideProject(rel)
        return joined

    def is_inside(self, rel: str, within: str | None = None) -> bool:
        try:
            self.abs(rel, within)
            return True
        except PathOutsideProject:
            return False

    @property
    def root_manifest(self) -> str:
        return self.config["root"]

    @property
    def formats_dir(self) -> str:
        return self.config["formats_dir"]

    @property
    def output_dir(self) -> str:
        return self.config["output_dir"]

    @property
    def diagrams_dir(self) -> str:
        return self.config["diagrams_dir"]

    @property
    def mermaid_cdn(self) -> dict:
        return self.config.get("mermaid_cdn") or DEFAULT_MERMAID_CDN


def find_project_dir(start: str | None) -> str:
    cur = os.path.abspath(start or os.getcwd())
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    probe = cur
    while True:
        if os.path.isfile(os.path.join(probe, CONFIG_NAME)):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            raise ConfigError(f"{CONFIG_NAME} が見つかりません（{cur} から上へ探しました）。先に init を実行してください")
        probe = parent


def load_project(start: str | None, issues: Issues | None = None) -> Project:
    root = find_project_dir(start)
    iss = issues if issues is not None else Issues()
    data, pos = yamlio.load_file(os.path.join(root, CONFIG_NAME), CONFIG_NAME, iss)
    if data is None:
        raise ConfigError("\n".join(i.human() for i in iss.errors))
    if not schemas.validate(schemas.CONFIG_SCHEMA, data, issues=iss, layer=2, file=CONFIG_NAME,
                            positions=pos, rule_prefix="config"):
        raise ConfigError("\n".join(i.human() for i in iss.errors))
    cdn = data.get("mermaid_cdn")
    if cdn is not None:
        integrity = cdn.get("integrity")
        if not isinstance(integrity, str) or not SRI_RE.match(integrity.strip()):
            path = ("mermaid_cdn", "integrity") if "integrity" in cdn else ("mermaid_cdn",)
            iss.error(2, "config.mermaid_integrity",
                      "mermaid_cdn の配信元を変えるときは、SRI のハッシュ（sha256-…・sha384-…・sha512-…）を "
                      "integrity に必ず指定してください。版を固定するための決まりです",
                      file=CONFIG_NAME, path=path, positions=pos)
            raise ConfigError("\n".join(i.human() for i in iss.errors))
    cfg = dict(DEFAULTS)
    cfg.update(data)
    proj = Project(root_dir=root, config=cfg)
    for key in ("root", "formats_dir", "output_dir", "diagrams_dir", "theme", "svg_rules_override"):
        v = cfg[key]
        if v is None:
            continue
        if os.path.isabs(v) or ".." in v.replace("\\", "/").split("/") or not proj.is_inside(v):
            raise ConfigError(f"{CONFIG_NAME}: {key} はプロジェクト内の相対パスにしてください"
                              "（.. やプロジェクトの外を指すシンボリックリンクは使えません）")
    return proj


def config_template() -> str:
    return (
        "# SDF の設定ファイル。パスはこのファイルからの相対パス。\n"
        "sdf_version: 1\n"
        "root: sdf.yaml              # ルートマニフェスト\n"
        "formats_dir: formats        # フォーマット（スキーマと展開ルール）の置き場所\n"
        "output_dir: build           # build の出力先\n"
        "diagrams_dir: diagrams      # 確定済みSVGとロックファイルの置き場所\n"
        "theme: null                 # 追加のCSS（標準テーマの後に読み込む）\n"
        "svg_rules_override: null    # SVG変換ルールのスタイル上書き（Markdown）\n"
        "diagram_model: null         # diagram commit でロックに記録するモデル名の既定値\n"
        "ignore: []                  # 孤立ファイル検出から外すパス（前方一致）\n"
    )
