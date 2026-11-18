"""Evaluation: retrieval hit rate, citation accuracy, EN/FR answer agreement.

    python -m policypair.evaluate --backend offline      # free, deterministic
    python -m policypair.evaluate --backend cohere       # real models, cached

Metrics (all over the 60 questions unless noted)
  retrieval  hit@1/@3/@k and MRR of the reranked evidence; recall@40 of the
             vector-search candidate pool (shows what rerank had to work with)
  citation   citation_hit   – answer cites >= 1 expected section
             citation_prec  – share of cited sections that are expected
             grounded       – every citation points at evidence we supplied
  agreement  per EN/FR pair: Jaccard of cited provisions (pair_ids), same
             top-1 provision, and cross-lingual cosine of the two answers
             (needs a cross-lingual embedder, i.e. the Cohere backend)
  language   answer is in the question's language
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import EVAL_DIR, settings as load_settings
from .ingest import Chunk, load_chunks
from .pipeline import PolicyPair, detect_lang


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for a, b in {"‑": "-", "‐": "-", "–": "-", "’": "'", " ": " "}.items():
        s = s.replace(a, b)
    return s.lower()


@dataclass(frozen=True)
class Spec:
    doc: str
    clause: str | None = None
    anchor: str | None = None
    needle: str | None = None

    @classmethod
    def parse(cls, s: str) -> "Spec":
        if "#" in s:
            doc, rest = s.split("#", 1)
            anchor, _, needle = rest.partition("~")
            return cls(doc, anchor=anchor, needle=needle or None)
        doc, clause = s.split(":", 1)
        return cls(doc, clause=clause)


def _clause_match(spec: str, clauses: list[str]) -> bool:
    return any(c == spec or c.startswith(spec + ".") or spec.startswith(c + ".") for c in clauses)


def matches(spec: Spec, chunk: Chunk, en_text: str) -> bool:
    if chunk.doc_id != spec.doc:
        return False
    if spec.clause is not None:
        return _clause_match(spec.clause, chunk.clauses)
    if spec.anchor not in chunk.anchors:
        return False
    return spec.needle is None or _norm(spec.needle) in _norm(en_text)


class Gold:
    def __init__(self, chunks: list[Chunk]):
        self.en_text = {c.pair_id: c.text for c in chunks if c.lang == "en"}
        self.chunks = chunks

    def is_relevant(self, specs: list[Spec], chunk: Chunk) -> bool:
        return any(matches(s, chunk, self.en_text.get(chunk.pair_id, "")) for s in specs)

    def unresolved(self, specs: list[Spec]) -> list[Spec]:
        """Specs that match no chunk at all (a broken gold label)."""
        return [s for s in specs if not any(matches(s, c, self.en_text.get(c.pair_id, ""))
                                            for c in self.chunks)]


def load_questions(path: Path = EVAL_DIR / "questions.jsonl") -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 3) if xs else None


def run(backend, questions: list[dict] | None = None, chunks: list[Chunk] | None = None,
        settings=None, with_answers: bool = True, progress: bool = False) -> dict:
    s = settings or load_settings()
    chunks = chunks or load_chunks()
    questions = questions or load_questions()
    gold = Gold(chunks)
    pp = PolicyPair(chunks, backend, s)

    rows = []
    for qi, q in enumerate(questions):
        specs = [Spec.parse(x) for x in q["expected"]]
        cands = pp.search(q["question"], q["lang"])
        recall_pool = any(gold.is_relevant(specs, h.chunk) for h in cands)
        if with_answers:
            ans = pp.answer(q["question"], q["lang"])
            hits = ans.hits
        else:
            ans, hits = None, pp.retrieve(q["question"], q["lang"])
        rel = [gold.is_relevant(specs, h.chunk) for h in hits]
        first = next((i for i, r in enumerate(rel) if r), None)
        row = {
            "id": q["id"], "pair": q["pair"], "lang": q["lang"], "type": q["type"],
            "retrieved": [h.chunk.label for h in hits],
            "retrieved_pairs": [h.pair_id for h in hits],
            "matched_lang": [h.matched_lang for h in hits],
            "hit@1": int(first == 0), "hit@3": int(first is not None and first < 3),
            "hit@k": int(first is not None), "rr": 0.0 if first is None else 1.0 / (first + 1),
            "recall@pool": int(recall_pool),
        }
        if ans is not None:
            supplied = {h.chunk.chunk_id for h in hits}
            cited = ans.cited
            good = [gold.is_relevant(specs, c) for c in cited]
            row.update({
                "answer": ans.text,
                "cited": [c.label for c in cited],
                "cited_pairs": [c.pair_id for c in cited],
                "citation_hit": int(any(good)),
                "citation_prec": (sum(good) / len(good)) if cited else 0.0,
                "grounded": int(all(c.chunk_id in supplied for c in cited)),
                "lang_ok": int(detect_lang(ans.text) == q["lang"]),
            })
        rows.append(row)
        if progress:
            print(f"  [{qi + 1:2d}/{len(questions)}] {q['id']} hit@k={row['hit@k']}"
                  + (f" cite={row['citation_hit']}" if ans else ""), flush=True)

    # ------------------------------------------------------------ pair agreement
    by_pair: dict[str, dict] = {}
    for r in rows:
        by_pair.setdefault(r["pair"], {})[r["lang"]] = r
    agree = []
    sem_inputs = []
    for pid, d in sorted(by_pair.items()):
        if "en" not in d or "fr" not in d:
            continue
        en, fr = d["en"], d["fr"]
        a = {"pair": pid,
             "same_top1": int(en["retrieved_pairs"][:1] == fr["retrieved_pairs"][:1]),
             "retrieval_jaccard": _jacc(en["retrieved_pairs"][:3], fr["retrieved_pairs"][:3])}
        if with_answers:
            a["citation_jaccard"] = _jacc(en["cited_pairs"], fr["cited_pairs"])
            a["both_correct"] = int(en["citation_hit"] and fr["citation_hit"])
            sem_inputs.append((pid, en["answer"], fr["answer"]))
        agree.append(a)
    if with_answers and getattr(backend, "cross_lingual", False) and sem_inputs:
        vecs = backend.embed([x for _, e, f in sem_inputs for x in (e, f)], "clustering")
        vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
        for a, i in zip(agree, range(0, len(vecs), 2)):
            a["answer_cosine"] = round(float(vecs[i] @ vecs[i + 1]), 4)

    def agg(lang=None):
        rs = [r for r in rows if lang is None or r["lang"] == lang]
        out = {k: _mean([r[k] for r in rs]) for k in ("hit@1", "hit@3", "hit@k", "rr", "recall@pool")}
        out["mrr"] = out.pop("rr")
        if with_answers:
            for k in ("citation_hit", "citation_prec", "grounded", "lang_ok"):
                out[k] = _mean([r[k] for r in rs])
        out["n"] = len(rs)
        return out

    summary = {
        "backend": backend.name, "models": _models(backend, s),
        "k": s.rerank_k, "pool": s.retrieve_k,
        "overall": agg(), "en": agg("en"), "fr": agg("fr"),
        "agreement": {k: _mean([a.get(k) for a in agree])
                      for k in ("same_top1", "retrieval_jaccard", "citation_jaccard",
                                "both_correct", "answer_cosine")},
        "n_pairs": len(agree),
    }
    return {"summary": summary, "rows": rows, "pairs": agree}


def _jacc(a, b) -> float:
    a, b = set(a), set(b)
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def _models(backend, s) -> dict:
    if backend.name == "cohere":
        return {"embed": s.embed_model, "rerank": s.rerank_model, "chat": s.chat_model}
    return {"embed": "hashed char-4gram", "rerank": "bm25-lite", "chat": "extractive"}


def to_markdown(res: dict) -> str:
    s = res["summary"]
    L = [f"# PolicyPair eval — backend `{s['backend']}`", "",
         f"Models: {s['models']}  ·  evidence k={s['k']}  ·  candidate pool={s['pool']}", "",
         "| metric | overall | EN | FR |", "|---|---|---|---|"]
    for k in s["overall"]:
        if k == "n":
            continue
        L.append(f"| {k} | {s['overall'][k]} | {s['en'][k]} | {s['fr'][k]} |")
    L += ["", f"**EN/FR agreement** over {s['n_pairs']} pairs:", ""]
    for k, v in s["agreement"].items():
        L.append(f"- {k}: {v if v is not None else 'n/a'}")
    misses = [r for r in res["rows"] if not r["hit@k"]]
    if misses:
        L += ["", f"**Retrieval misses ({len(misses)}):** " + ", ".join(r["id"] for r in misses)]
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    from .backends import get_backend
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="auto", choices=["auto", "offline", "cohere"])
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    be = get_backend(a.backend)
    t0 = time.time()
    res = run(be, with_answers=not a.retrieval_only, progress=not a.quiet)
    res["summary"]["seconds"] = round(time.time() - t0, 1)
    out = EVAL_DIR / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{be.name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    md = to_markdown(res)
    (out / f"{be.name}.md").write_text(md, encoding="utf-8")
    print(md)
    if be.name == "cohere":
        from . import usage
        print("API usage to date:", json.dumps(usage.summarize(load_settings())))


if __name__ == "__main__":
    main()
