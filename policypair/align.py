"""Align EN<->FR glossary entries (definitions are alphabetised per language).

    PP_CALLS_PER_MIN=9 python -m policypair.align      # writes data/processed/glossary_alignment.json

Uses the multilingual embedder (cached) to score every EN definition against
every FR definition in the same glossary, then takes a one-to-one greedy
assignment. The output is a small, human-reviewable JSON file that ingestion
reads; it is committed so ingestion itself stays deterministic and offline.
"""
from __future__ import annotations

import json

import numpy as np

from .backends import get_backend
from .ingest import ALIGN_FILE, definition_runs, load_sources, parse_pair

REVIEW_BELOW = 0.60   # flag matches under this cosine, or with a thin margin
MARGIN = 0.05


def assign(sim: np.ndarray) -> list[int]:
    """Greedy one-to-one: repeatedly take the highest remaining (en, fr) pair."""
    n = sim.shape[0]
    perm = [-1] * n
    used_en, used_fr = set(), set()
    for flat in np.argsort(-sim, axis=None):
        i, j = divmod(int(flat), sim.shape[1])
        if i in used_en or j in used_fr:
            continue
        perm[i] = j
        used_en.add(i)
        used_fr.add(j)
        if len(used_en) == n:
            break
    return perm


def main() -> None:
    be = get_backend("cohere")
    out, flagged = {}, []
    for src in load_sources()["documents"]:
        en, fr = parse_pair(src)
        for start, end in definition_runs(en):
            e = [b.text for b in en[start:end]]
            f = [b.text for b in fr[start:end]]
            ve, vf = be.embed(e, "clustering"), be.embed(f, "clustering")
            ve /= np.linalg.norm(ve, axis=1, keepdims=True)
            vf /= np.linalg.norm(vf, axis=1, keepdims=True)
            sim = ve @ vf.T
            perm = assign(sim)
            rows = []
            for i, j in enumerate(perm):
                second = np.partition(sim[i], -2)[-2] if sim.shape[1] > 1 else 0.0
                score, margin = float(sim[i, j]), float(sim[i, j] - second)
                term_en, term_fr = e[i].split(":", 1)[0], f[j].split(":", 1)[0]
                rows.append({"en": term_en, "fr": term_fr, "score": round(score, 3),
                             "margin": round(margin, 3)})
                if score < REVIEW_BELOW or margin < MARGIN:
                    flagged.append(f"{src['doc_id']}: {term_en!r} -> {term_fr!r} "
                                   f"(cos {score:.2f}, margin {margin:.2f})")
            out.setdefault(src["doc_id"], {})[str(start)] = {"perm": perm, "pairs": rows}
            print(f"{src['doc_id']:9s} glossary @{start}: {end - start} terms, "
                  f"min cos {min(r['score'] for r in rows):.2f}")
    ALIGN_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {ALIGN_FILE.name}; {len(flagged)} pairs flagged for review")
    for f in flagged:
        print("  REVIEW", f)


if __name__ == "__main__":
    main()
