"""Prebuilt embedding index, so a deployed container starts without embed calls.

    python -m policypair.index        # writes data/index/embeddings.npz from the cache

The file records the embedding model and a hash of every chunk's embed_text; it
is used only when both match the running corpus, otherwise the app re-embeds
(through the on-disk cache) as before.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from .config import INDEX_DIR

INDEX_FILE = INDEX_DIR / "embeddings.npz"


def corpus_hash(chunks) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c.chunk_id.encode())
        h.update(b"\0")
        h.update(c.embed_text.encode())
        h.update(b"\1")
    return h.hexdigest()


def save_index(matrix: np.ndarray, chunks, model: str, path=INDEX_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"model": model, "corpus_sha256": corpus_hash(chunks), "n": len(chunks),
            "dim": int(matrix.shape[1])}
    np.savez_compressed(path, matrix=matrix.astype(np.float32), meta=json.dumps(meta))


def load_index(chunks, model: str, path=INDEX_FILE):
    """The matrix if it matches this corpus and model, else None."""
    if not path.exists():
        return None
    with np.load(path, allow_pickle=False) as z:
        meta = json.loads(str(z["meta"]))
        if meta.get("model") != model or meta.get("corpus_sha256") != corpus_hash(chunks):
            return None
        m = z["matrix"]
    return m if m.shape[0] == len(chunks) else None


def main() -> None:
    from .backends import get_backend
    from .config import settings
    from .ingest import load_chunks
    s = settings()
    be = get_backend("cohere", s)
    chunks = load_chunks()
    m = be.embed([c.embed_text for c in chunks], "search_document")   # cached: no new calls
    save_index(m, chunks, s.embed_model)
    print(f"wrote {INDEX_FILE.name}: {m.shape[0]} x {m.shape[1]} ({s.embed_model}), "
          f"{INDEX_FILE.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
