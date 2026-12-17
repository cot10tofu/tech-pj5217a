"""mermaid.js の配信元: 既定は版固定・SRI 付き。上書きするときは SRI のハッシュが必須。"""
import pytest

from conftest import Runner  # noqa: F401
from sdflib.config import DEFAULT_MERMAID_CDN, SRI_RE

URL = "https://example.com/mermaid@13.0.0/mermaid.min.js"
HASH = "sha384-" + "A" * 64


def set_cdn(r, body):
    r.write("sdf.config.yaml", r.read("sdf.config.yaml").rstrip("\n") + "\nmermaid_cdn:\n" + body)


def test_default_is_pinned_with_sri():
    assert "@13.0.0/" in DEFAULT_MERMAID_CDN["url"]
    assert SRI_RE.match(DEFAULT_MERMAID_CDN["integrity"])


@pytest.mark.parametrize("body", [
    f"  url: {URL}\n",                                   # integrity がない
    f"  url: {URL}\n  integrity: ''\n",                  # 空
    f"  url: {URL}\n  integrity: null\n",                # null
    f"  url: {URL}\n  integrity: md5-abcdef\n",          # 使えないアルゴリズム
    f"  url: {URL}\n  integrity: 'sha384-ab cd'\n",      # 形が崩れている
])
def test_override_without_valid_sri_is_error(sample, body):
    set_cdn(sample, body)
    p = sample("validate")
    assert p.returncode == 2 and "config.mermaid_integrity" in p.stderr
    assert sample("build").returncode == 2
    assert not sample.exists("build")


def test_override_with_sri(sample):
    set_cdn(sample, f"  url: {URL}\n  integrity: {HASH}\n")
    sample("build", "--to", "html", check=0)
    html = sample.read("build/library-requirements.html")
    assert URL in html and HASH in html


def test_override_with_multiple_hashes(sample):
    set_cdn(sample, f"  url: {URL}\n  integrity: '{HASH} sha512-{'B' * 86}=='\n")
    assert sample("validate").returncode == 0
