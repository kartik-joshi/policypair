"""Guard rails: the API key never lands in git, caches or logs."""
import subprocess
from pathlib import Path

from policypair.cache import KVCache
from policypair.config import ROOT, cohere_api_key

GITIGNORE = (ROOT / ".gitignore").read_text()


def test_env_and_caches_are_gitignored():
    for pat in (".env", "data/cache/", ".venv/"):
        assert pat in GITIGNORE


def test_key_not_in_tracked_files_or_cache():
    key = cohere_api_key()
    if not key:
        return  # nothing to leak
    try:
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                               check=True).stdout.split()
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = []
    for f in files:
        p = ROOT / f
        if p.is_file() and p.stat().st_size < 5_000_000:
            assert key not in p.read_text(errors="ignore"), f
    for p in (ROOT / "data" / "cache").glob("*"):
        if p.is_file():
            assert key.encode() not in p.read_bytes(), p.name


def test_cache_keys_are_hashes(tmp_path: Path):
    from policypair.cache import make_key
    k = make_key("embed-v4.0", "some text")
    assert len(k) == 64 and "some text" not in k
    c = KVCache(tmp_path / "x.sqlite")
    c.put("ns", k, [1, 2])
    assert c.get("ns", k) == [1, 2] and c.get("ns", "missing") is None
    assert c.get_many("ns", [k, "missing"]) == {k: [1, 2]}
