"""SDF (Structured Document Framework) のスクリプト本体。

同梱ライブラリ（ruamel.yaml, fastjsonschema）は _vendor/ に置き、
ここで import パスの先頭に追加する。AI は呼び出さない。
"""
from __future__ import annotations

import os
import sys

__version__ = "1.0.0"

_VENDOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

if sys.version_info < (3, 10):  # pragma: no cover
    raise SystemExit("SDF には Python 3.10 以上が必要です")
