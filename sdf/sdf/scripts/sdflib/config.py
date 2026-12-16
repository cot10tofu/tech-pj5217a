"""設定ファイル sdf.config.yaml の読み込みとプロジェクトの場所の特定。"""
from __future__ import annotations

import os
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


@dataclass
class Project:
    root_dir: str
    config: dict = field(default_factory=dict)

    def abs(self, rel: str) -> str:
        return os.path.normpath(os.path.join(self.root_dir, rel))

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
    cfg = dict(DEFAULTS)
    cfg.update(data)
    for key in ("root", "formats_dir", "output_dir", "diagrams_dir"):
        v = cfg[key]
        if os.path.isabs(v) or ".." in v.replace("\\", "/").split("/"):
            raise ConfigError(f"{CONFIG_NAME}: {key} はプロジェクト内の相対パスにしてください")
    return Project(root_dir=root, config=cfg)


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
