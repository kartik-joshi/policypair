"""Paths, model names and secret handling.

The Cohere API key is read from the environment (or `.env`) and is never
printed, logged, cached or written to disk by this package.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW_DIR = DATA / "raw"
PROCESSED_DIR = DATA / "processed"
CACHE_DIR = Path(os.getenv("PP_CACHE_DIR") or DATA / "cache")   # writable; /tmp in containers
INDEX_DIR = DATA / "index"                                         # prebuilt embeddings (read-only)
SOURCES_FILE = DATA / "sources.json"
CHUNKS_FILE = PROCESSED_DIR / "chunks.jsonl"
EVAL_DIR = ROOT / "eval"


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    embed_model: str = "embed-v4.0"
    rerank_model: str = "rerank-v3.5"
    chat_model: str = "command-a-03-2025"
    retrieve_k: int = 40      # candidates from vector search
    rerank_k: int = 6         # evidence passed to the generator
    rerank_pool: int = 12     # reranked candidates the evidence is chosen from
    query_rewrite: bool = False  # rewrite the question into policy vocabulary (EN+FR) before search
    section_cap: int = 0      # max evidence chunks per section; 0 = off (a 2026-11 sweep found no gain)
    # Approximate list prices in USD; verify against cohere.com/pricing.
    prices: dict = field(default_factory=lambda: {
        "embed_per_1m_tokens": 0.12,
        "rerank_per_1k_searches": 2.00,
        "chat_in_per_1m_tokens": 2.50,
        "chat_out_per_1m_tokens": 10.00,
    })


def settings() -> Settings:
    _load_dotenv()
    kw = {}
    for name, env in [("embed_model", "PP_EMBED_MODEL"),
                      ("rerank_model", "PP_RERANK_MODEL"),
                      ("chat_model", "PP_CHAT_MODEL")]:
        if os.getenv(env):
            kw[name] = os.environ[env]
    if os.getenv("PP_QUERY_REWRITE"):
        kw["query_rewrite"] = os.environ["PP_QUERY_REWRITE"].strip().lower() in ("1", "true", "yes", "on")
    if os.getenv("PP_RERANK_POOL"):
        kw["rerank_pool"] = int(os.environ["PP_RERANK_POOL"])
    if os.getenv("PP_SECTION_CAP"):
        kw["section_cap"] = int(os.environ["PP_SECTION_CAP"])
    return Settings(**kw)


def cohere_api_key() -> str | None:
    """Return the key without ever echoing it. None when not configured."""
    _load_dotenv()
    key = os.getenv("COHERE_API_KEY") or os.getenv("CO_API_KEY")
    return key.strip() if key and key.strip() else None


def mask(secret: str | None) -> str:
    if not secret:
        return "<unset>"
    return f"<set, {len(secret)} chars>"
