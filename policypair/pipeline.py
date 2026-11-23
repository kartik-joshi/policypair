"""Pair-aware retrieval and cited answer generation.

1. Vector search over ALL chunks (EN and FR) with the multilingual embedding,
   so a French question can match English text and vice versa.
2. Collapse hits by `pair_id`: a provision found in either language counts once.
3. Swap each provision to the question's language (its paired chunk), then
   rerank those texts against the question.
4. Generate with Command A over the top provisions; the model's grounded
   citations point at chunk ids, which map back to exact sections + URLs.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .backends import Generation
from .config import Settings
from .ingest import Chunk

_FR_HINTS = re.compile(
    r"\b(le|la|les|des|du|une|est|sont|quels?|quelles?|quand|comment|doit|doivent|pourquoi|"
    r"selon|aux|ministère|exigences?|décision|lorsqu|qu|où)\b|[àâçéèêëîïôûùüÿœ]", re.I)


def detect_lang(text: str) -> str:
    words = max(len(text.split()), 1)
    return "fr" if len(_FR_HINTS.findall(text)) / words > 0.12 else "en"


@dataclass
class Hit:
    pair_id: str
    chunk: Chunk               # in the question's language
    other: Chunk | None        # the paired chunk in the other official language
    vector_score: float
    rerank_score: float = 0.0
    matched_lang: str = ""     # language of the chunk that won vector search


@dataclass
class Answer:
    question: str
    lang: str
    text: str
    hits: list                 # list[Hit] passed to the generator (ranked)
    cited: list = field(default_factory=list)   # list[Chunk] actually cited, in order
    spans: list = field(default_factory=list)   # [(start, end, [labels])]
    cached: bool = False
    rewrite: dict | None = None                 # {'en','fr'} search rewrites, if enabled

    def render(self) -> str:
        """Answer with numbered inline markers and a source list (both languages)."""
        n = {c.chunk_id: i + 1 for i, c in enumerate(self.cited)}
        out, last = [], 0
        for s, e, ids in sorted(self.spans, key=lambda x: x[1]):
            marks = "".join(f"[{n[i]}]" for i in dict.fromkeys(ids) if i in n)
            out.append(self.text[last:e] + marks)
            last = e
        out.append(self.text[last:])
        head = "Sources" if self.lang == "en" else "Sources"
        lines = ["".join(out).strip(), "", head + ":"]
        by_id = {h.chunk.chunk_id: h for h in self.hits}
        for c in self.cited:
            other = by_id[c.chunk_id].other if c.chunk_id in by_id else None
            alt = f"\n      ({'FR' if self.lang == 'en' else 'EN'}: {other.url})" if other else ""
            lines.append(f"  [{n[c.chunk_id]}] {c.label} — {c.title}\n      {c.url}{alt}")
        return "\n".join(lines)


def section_key(c: Chunk) -> str:
    """The unit evidence diversity is measured over: a TBS clause's first two levels
    (e.g. 'dadm 6.3'), otherwise the innermost heading (e.g. 'genai s24' = the FAQ)."""
    if c.clauses:
        return f"{c.doc_id} " + ".".join(c.clauses[0].split(".")[:2])
    return f"{c.doc_id} " + (c.anchors[-1] if c.anchors else c.section_anchor)


def diversify(hits: list[Hit], k: int, cap: int) -> list[Hit]:
    """Keep rerank order but take at most `cap` hits per section; backfill from the
    overflow if fewer than k distinct-enough hits exist. cap=0 disables."""
    if not cap:
        return hits[:k]
    out, overflow, seen = [], [], {}
    for h in hits:
        key = section_key(h.chunk)
        if seen.get(key, 0) < cap:
            out.append(h)
            seen[key] = seen.get(key, 0) + 1
        else:
            overflow.append(h)
        if len(out) == k:
            return out
    return out + overflow[: k - len(out)]


class PolicyPair:
    def __init__(self, chunks: list[Chunk], backend, settings: Settings):
        self.backend = backend
        self.s = settings
        self.chunks = chunks
        self.by_id = {c.chunk_id: c for c in chunks}
        self.pairs: dict[str, dict[str, Chunk]] = {}
        for c in chunks:
            self.pairs.setdefault(c.pair_id, {})[c.lang] = c
        self.matrix = None
        if backend.name == "cohere":                 # prebuilt index: no embed calls at startup
            from .index import load_index
            self.matrix = load_index(chunks, settings.embed_model)
        self.index_source = "prebuilt" if self.matrix is not None else "embedded"
        if self.matrix is None:
            self.matrix = backend.embed([c.embed_text for c in chunks], "search_document")

    # ---------------------------------------------------------------- retrieval

    def queries_for(self, question: str, lang: str) -> tuple[list[str], dict | None]:
        """The original question, plus its EN and FR policy-vocabulary rewrites if enabled."""
        if not self.s.query_rewrite:
            return [question], None
        rw = self.backend.rewrite(question, lang)
        qs = [question] + [rw[L] for L in ("en", "fr") if rw.get(L) and rw[L] != question]
        return list(dict.fromkeys(qs)), rw

    def search(self, question: str, lang: str | None = None, k: int | None = None,
               queries: list[str] | None = None) -> list[Hit]:
        """Vector search, collapsed by provision, in the question's language.
        With several queries (question + rewrites), each chunk keeps its best match."""
        lang = lang or detect_lang(question)
        k = k or self.s.retrieve_k
        if queries is None:
            queries, _ = self.queries_for(question, lang)
        qv = self.backend.embed(queries, "search_query")
        sims = (self.matrix @ qv.T).max(axis=1)
        order = np.argsort(-sims)
        hits, seen = [], set()
        for i in order:
            c = self.chunks[i]
            if not self.backend.cross_lingual and c.lang != lang:
                continue   # offline vectors are not cross-lingual: stay in-language
            if c.pair_id in seen:
                continue
            seen.add(c.pair_id)
            pair = self.pairs[c.pair_id]
            mine = pair.get(lang, c)
            other = pair.get("fr" if lang == "en" else "en")
            hits.append(Hit(c.pair_id, mine, other, float(sims[i]), matched_lang=c.lang))
            if len(hits) >= k:
                break
        return hits

    def retrieve(self, question: str, lang: str | None = None, top_n: int | None = None,
                 rewrite_out: dict | None = None) -> list[Hit]:
        lang = lang or detect_lang(question)
        top_n = top_n or self.s.rerank_k
        queries, rw = self.queries_for(question, lang)
        if rewrite_out is not None and rw:
            rewrite_out.update(rw)
        cands = self.search(question, lang, queries=queries)
        docs = [f"{h.chunk.title} — {' > '.join(h.chunk.heading_path)}\n{h.chunk.text}" for h in cands]
        # The reranker sees the question plus its same-language rewrite (policy vocabulary).
        rq = question if not rw or rw.get(lang, question) == question else f"{question}\n{rw[lang]}"
        # Rerank the whole candidate list: one search unit either way (<=100 docs), and a
        # single cached ranking lets pool size / section cap be tuned without new calls.
        ranked = self.backend.rerank(rq, docs, len(docs))
        pool = max(top_n, self.s.rerank_pool) if self.s.section_cap else top_n
        hits = []
        for idx, score in ranked[:pool]:
            h = cands[idx]
            h.rerank_score = score
            hits.append(h)
        return diversify(hits, top_n, self.s.section_cap)

    # ---------------------------------------------------------------- generation

    def answer(self, question: str, lang: str | None = None) -> Answer:
        lang = lang or detect_lang(question)
        rewrite: dict = {}
        hits = self.retrieve(question, lang, rewrite_out=rewrite)
        documents = [{"id": h.chunk.chunk_id,
                      "title": f"{h.chunk.label} — {h.chunk.title}",
                      "text": f"{' > '.join(h.chunk.heading_path)}\n{h.chunk.text}"} for h in hits]
        gen: Generation = self.backend.generate(question, lang, documents)
        cited, spans = [], []
        for c in gen.citations:
            ids = [i for i in c.doc_ids if i in self.by_id]
            for i in ids:
                if self.by_id[i] not in cited:
                    cited.append(self.by_id[i])
            spans.append((c.start, c.end, ids))
        return Answer(question, lang, gen.text, hits, cited, spans, gen.cached, rewrite or None)
