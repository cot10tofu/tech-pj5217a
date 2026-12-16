#!/usr/bin/env python3
"""SDF のコマンド入口。使い方: python3 sdf.py <command> ...  （詳しくは SKILL.md）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sdflib.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
