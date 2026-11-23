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
import re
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


_ABSTAIN = re.compile("|".join([
    # EN
    r"\b(?:do|does|did) not (?:contain|provide|include|address|mention|specify|say|cover|state|answer|discuss)",
    r"\bno (?:information|mention|details?|reference)\b", r"\bnot (?:covered|addressed|mentioned|specified|provided|stated)\b",
    r"\bcannot (?:answer|determine|find)\b", r"\bunable to (?:answer|determine|find)\b",
    r"\b(?:could not|couldn't|did not|didn't) find (?:any )?(?:relevant )?information\b",
    # FR
    r"\bne (?:contiennent|contient|fournissent|fournit|précisent|précise|mentionnent|mentionne|traitent|traite|"
    r"répondent|répond|abordent|aborde|indiquent|indique|permettent|permet|donnent|donne)\s+pas\b",
    r"\baucune? (?:information|renseignement|mention|précision|donnée)", r"\bpas (?:précisé|mentionné|indiqué|abordé)",
    r"\bn'ai pas trouvé\b", r"\bne (?:peux|puis) pas répondre\b",
]), re.I)


def is_abstention(text: str, n_cited: int) -> bool:
    """The answer declines: nothing cited, or an explicit 'the excerpts don't cover this'."""
    return n_cited == 0 or bool(_ABSTAIN.search(_norm(text)))


def key_terms_ok(text: str, groups: list[list[str]]) -> bool | None:
    """Every group needs at least one alternative present (AND of ORs). None if no groups."""
    if not groups:
        return None
    t = _norm(text)
    return all(any(_norm(alt) in t for alt in g) for g in groups)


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
        answerable = q.get("answerable", True)
        cands = pp.search(q["question"], q["lang"])       # uses rewrites too when enabled
        recall_pool = any(gold.is_relevant(specs, h.chunk) for h in cands)
        if with_answers:
            ans = pp.answer(q["question"], q["lang"])
            hits = ans.hits
        else:
            ans, hits = None, pp.retrieve(q["question"], q["lang"])
        rel = [gold.is_relevant(specs, h.chunk) for h in hits]
        first = next((i for i, r in enumerate(rel) if r), None)
        R = (lambda v: v) if answerable else (lambda v: None)   # retrieval metrics: answerable only
        row = {
            "id": q["id"], "pair": q["pair"], "lang": q["lang"], "type": q["type"],
            "answerable": answerable,
            "retrieved": [h.chunk.label for h in hits],
            "retrieved_pairs": [h.pair_id for h in hits],
            "matched_lang": [h.matched_lang for h in hits],
            "top_rerank": round(hits[0].rerank_score, 4) if hits else 0.0,
            "hit@1": R(int(first == 0)), "hit@3": R(int(first is not None and first < 3)),
            "hit@k": R(int(first is not None)), "rr": R(0.0 if first is None else 1.0 / (first + 1)),
            "recall@pool": R(int(recall_pool)),
        }
        if ans is not None:
            supplied = {h.chunk.chunk_id for h in hits}
            cited = ans.cited
            good = [gold.is_relevant(specs, c) for c in cited]
            abstained = is_abstention(ans.text, len(cited))
            kt = key_terms_ok(ans.text, q.get("must_mention", []))
            cit_hit = int(any(good))
            row.update({
                "rewrite": ans.rewrite,
                "answer": ans.text,
                "cited": [c.label for c in cited],
                "cited_pairs": [c.pair_id for c in cited],
                "citation_hit": R(cit_hit),
                "citation_prec": R((sum(good) / len(good)) if cited else 0.0),
                "grounded": int(all(c.chunk_id in supplied for c in cited)),
                "lang_ok": int(detect_lang(ans.text) == q["lang"]),
                "abstained": int(abstained),
                "key_terms": None if kt is None else int(kt),
                # the behaviour we want: grounded correct answer, or a refusal when out of scope
                "correct": int(abstained) if not answerable
                else int(bool(cit_hit) and kt is not False and not (abstained and not cit_hit)),
            })
        rows.append(row)
        if progress:
            print(f"  [{qi + 1:2d}/{len(questions)}] {q['id']} hit@k={row['hit@k']}"
                  + (f" correct={row['correct']}" if ans else ""), flush=True)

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
            a["both_correct"] = int(en["correct"] and fr["correct"])
            a["same_behaviour"] = int(en["abstained"] == fr["abstained"])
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
            for k in ("citation_hit", "citation_prec", "grounded", "lang_ok", "key_terms", "correct"):
                out[k] = _mean([r[k] for r in rs])
            ans_rows = [r for r in rs if r["answerable"]]
            una_rows = [r for r in rs if not r["answerable"]]
            if una_rows:
                out["abstain_when_unanswerable"] = _mean([r["abstained"] for r in una_rows])
                out["false_abstain"] = _mean([int(r["abstained"] and not r["citation_hit"]) for r in ans_rows])
        out["n"] = len(rs)
        return out

    by_type = {}
    if with_answers:
        for t in sorted({r["type"] for r in rows}):
            rs = [r for r in rows if r["type"] == t]
            by_type[t] = {"n": len(rs), "correct": _mean([r["correct"] for r in rs]),
                          "hit@k": _mean([r["hit@k"] for r in rs]),
                          "key_terms": _mean([r["key_terms"] for r in rs]),
                          "abstained": _mean([r["abstained"] for r in rs])}
    tops = {"answerable": sorted(r["top_rerank"] for r in rows if r["answerable"]),
            "unanswerable": sorted(r["top_rerank"] for r in rows if not r["answerable"])}

    summary = {
        "backend": backend.name, "models": _models(backend, s),
        "k": s.rerank_k, "pool": s.retrieve_k,
        "overall": agg(), "en": agg("en"), "fr": agg("fr"),
        "agreement": {k: _mean([a.get(k) for a in agree])
                      for k in ("same_top1", "retrieval_jaccard", "citation_jaccard",
                                "both_correct", "same_behaviour", "answer_cosine")},
        "n_pairs": len(agree),
        "by_type": by_type,
        "top_rerank": {k: {"min": min(v), "median": statistics.median(v), "max": max(v)} if v else None
                       for k, v in tops.items()},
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
    L = [f"# PolicyPair eval — backend `{s['backend']}`, set `{s.get('set', 'main')}`", "",
         f"Models: {s['models']}  ·  evidence k={s['k']}  ·  candidate pool={s['pool']}", "",
         "| metric | overall | EN | FR |", "|---|---|---|---|"]
    for k in s["overall"]:
        if k == "n" or s["overall"][k] is None:
            continue
        L.append(f"| {k} | {s['overall'][k]} | {s['en'][k]} | {s['fr'][k]} |")
    L += ["", f"**EN/FR agreement** over {s['n_pairs']} pairs:", ""]
    for k, v in s["agreement"].items():
        L.append(f"- {k}: {v if v is not None else 'n/a'}")
    if s.get("by_type"):
        L += ["", "| type | n | correct | hit@k | key terms | abstained |", "|---|---|---|---|---|---|"]
        for t, v in s["by_type"].items():
            L.append(f"| {t} | {v['n']} | {v['correct']} | {v['hit@k']} | {v['key_terms']} | {v['abstained']} |")
    if s.get("top_rerank", {}).get("unanswerable"):
        L += ["", "Top rerank score — answerable: " + json.dumps(s["top_rerank"]["answerable"])
              + " · unanswerable: " + json.dumps(s["top_rerank"]["unanswerable"])]
    wrong = [r for r in res["rows"] if r.get("correct") == 0]
    if wrong:
        L += ["", f"**Incorrect behaviour ({len(wrong)}):** " + ", ".join(r["id"] for r in wrong)]
    misses = [r for r in res["rows"] if r["hit@k"] == 0]
    if misses:
        L += ["", f"**Retrieval misses ({len(misses)}):** " + ", ".join(r["id"] for r in misses)]
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    from .backends import get_backend
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="auto", choices=["auto", "offline", "cohere"])
    ap.add_argument("--retrieval-only", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--set", default="main", choices=["main", "hard"])
    ap.add_argument("--tag", default="", help="suffix for result files (keeps experiments apart)")
    a = ap.parse_args(argv)
    be = get_backend(a.backend)
    t0 = time.time()
    qfile = EVAL_DIR / ("questions.jsonl" if a.set == "main" else "hard_questions.jsonl")
    res = run(be, questions=load_questions(qfile), with_answers=not a.retrieval_only,
              progress=not a.quiet)
    res["summary"]["set"] = a.set
    res["summary"]["seconds"] = round(time.time() - t0, 1)
    out = EVAL_DIR / "results"
    out.mkdir(parents=True, exist_ok=True)
    stem = be.name if a.set == "main" else f"{be.name}-{a.set}"
    if a.tag:
        stem += f"-{a.tag}"
    res["summary"]["section_cap"] = load_settings().section_cap
    res["summary"]["query_rewrite"] = load_settings().query_rewrite
    (out / f"{stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    md = to_markdown(res)
    (out / f"{stem}.md").write_text(md, encoding="utf-8")
    print(md)
    if be.name == "cohere":
        from . import usage
        print("API usage to date:", json.dumps(usage.summarize(load_settings())))


if __name__ == "__main__":
    main()
