import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "sdf", "scripts", "sdf.py")
EXAMPLE = os.path.join(ROOT, "examples", "requirements")

sys.path.insert(0, os.path.join(ROOT, "sdf", "scripts"))


class Runner:
    def __init__(self, cwd):
        self.cwd = str(cwd)

    def __call__(self, *args, check=None):
        p = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.cwd, capture_output=True, text=True)
        if check is not None:
            assert p.returncode == check, f"exit {p.returncode}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}"
        return p

    def json(self, *args, check=None):
        p = self(*args, "--json", check=check)
        return json.loads(p.stdout)

    def write(self, rel, text):
        path = os.path.join(self.cwd, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(self, rel):
        with open(os.path.join(self.cwd, rel), encoding="utf-8") as fh:
            return fh.read()

    def exists(self, rel):
        return os.path.exists(os.path.join(self.cwd, rel))


@pytest.fixture
def sample(tmp_path):
    dst = tmp_path / "proj"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("build"))
    return Runner(dst)


@pytest.fixture
def empty(tmp_path):
    r = Runner(tmp_path / "p")
    os.makedirs(r.cwd)
    Runner(tmp_path)("init", "p", "--title", "テスト", check=0)
    return r


def rules(result):
    return {(i["rule"], i.get("file")) for i in result["issues"]}


def rule_names(result):
    return {i["rule"] for i in result["issues"]}
