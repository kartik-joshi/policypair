"""Command-line entry points.

    python -m policypair.ask "Who approves a Level IV system?"
    python -m policypair.ask "Qui approuve un système de niveau IV?" --backend cohere
    python -m policypair.ask --estimate      # projected cost of indexing + a full eval run
    python -m policypair.ask --usage         # billed usage so far (from the ledger)
"""
from __future__ import annotations

import argparse
import json

from . import usage
from .backends import get_backend
from .config import cohere_api_key, mask, settings as load_settings
from .ingest import load_chunks
from .pipeline import PolicyPair


def estimate(n_questions: int = 60) -> dict:
    """Upper-bound spend for: embedding the corpus once + one full eval run."""
    s = load_settings()
    chunks = load_chunks()
    tok = lambda chars: chars / 3.5                       # rough, EN/FR mixed text
    corpus_tokens = tok(sum(len(c.embed_text) for c in chunks))
    avg_evidence = tok(sum(len(c.text) for c in chunks) / len(chunks)) * s.rerank_k
    p = s.prices
    embed = corpus_tokens / 1e6 * p["embed_per_1m_tokens"]
    queries = n_questions * 30 / 1e6 * p["embed_per_1m_tokens"]
    rerank = n_questions / 1e3 * p["rerank_per_1k_searches"]
    chat = n_questions * ((avg_evidence + 400) / 1e6 * p["chat_in_per_1m_tokens"]
                          + 250 / 1e6 * p["chat_out_per_1m_tokens"])
    return {"chunks": len(chunks), "corpus_tokens_est": int(corpus_tokens),
            "usd": {"index_embed": round(embed, 4), "query_embed": round(queries, 4),
                    "rerank": round(rerank, 4), "chat": round(chat, 4),
                    "total": round(embed + queries + rerank + chat, 4)},
            "note": "re-runs hit the on-disk cache and cost $0"}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="?")
    ap.add_argument("--lang", choices=["en", "fr"])
    ap.add_argument("--backend", default="auto", choices=["auto", "offline", "cohere"])
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--usage", action="store_true")
    a = ap.parse_args(argv)
    if a.estimate:
        print(json.dumps(estimate(), indent=2))
        return
    if a.usage:
        print(json.dumps(usage.summarize(load_settings()), indent=2))
        return
    if not a.question:
        ap.error("ask a question, or use --estimate / --usage")
    be = get_backend(a.backend)
    print(f"[backend: {be.name}; COHERE_API_KEY {mask(cohere_api_key())}]\n")
    pp = PolicyPair(load_chunks(), be, load_settings())
    print(pp.answer(a.question, a.lang).render())


if __name__ == "__main__":
    main()
