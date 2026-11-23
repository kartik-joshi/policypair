"""Append-only ledger of billed Cohere usage, plus a cost estimate.

Only real (non-cached) API calls are recorded, so the ledger total is the
actual spend of this project to date (at the configured list prices).
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

from .config import CACHE_DIR, Settings

LEDGER = CACHE_DIR / "usage.jsonl"


def record(kind: str, model: str, *, input_tokens: float = 0, output_tokens: float = 0,
           search_units: float = 0, n_items: int = 0, ledger: Path | None = None) -> None:
    ledger = ledger or LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": round(time.time(), 3), "kind": kind, "model": model,
           "input_tokens": input_tokens or 0, "output_tokens": output_tokens or 0,
           "search_units": search_units or 0, "n_items": n_items}
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def summarize(settings: Settings, ledger: Path | None = None) -> dict:
    ledger = ledger or LEDGER
    totals = defaultdict(lambda: defaultdict(float))
    if ledger.exists():
        for line in ledger.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            t = totals[r["kind"]]
            t["calls"] += 1
            for f in ("input_tokens", "output_tokens", "search_units", "n_items"):
                t[f] += r.get(f, 0)
    p = settings.prices
    cost = {
        "embed": totals["embed"]["input_tokens"] / 1e6 * p["embed_per_1m_tokens"],
        "rerank": totals["rerank"]["search_units"] / 1e3 * p["rerank_per_1k_searches"],
        "chat": totals["chat"]["input_tokens"] / 1e6 * p["chat_in_per_1m_tokens"]
        + totals["chat"]["output_tokens"] / 1e6 * p["chat_out_per_1m_tokens"],
        "rewrite": totals["rewrite"]["input_tokens"] / 1e6 * p["chat_in_per_1m_tokens"]
        + totals["rewrite"]["output_tokens"] / 1e6 * p["chat_out_per_1m_tokens"],
    }
    return {"usage": {k: dict(v) for k, v in totals.items()},
            "cost_usd": {k: round(v, 4) for k, v in cost.items()},
            "total_usd": round(sum(cost.values()), 4)}
