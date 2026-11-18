import pytest

from policypair import usage
from policypair.config import CHUNKS_FILE, Settings
from policypair.ingest import ingest_all, load_chunks


@pytest.fixture(scope="session")
def chunks():
    if not CHUNKS_FILE.exists():
        ingest_all()
    return load_chunks()


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture(autouse=True)
def isolated_ledger(tmp_path, monkeypatch):
    """No test may write to the real usage ledger."""
    path = tmp_path / "usage.jsonl"
    monkeypatch.setattr(usage, "LEDGER", path)
    return path
