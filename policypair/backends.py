"""Model backends behind one small interface.

* CohereBackend  – Embed (multilingual) + Rerank + Command A, with every call
                   cached on disk and billed usage written to the ledger.
* OfflineBackend – deterministic, dependency-free stand-in (hashed n-gram
                   vectors, BM25-style rerank, extractive answers). It lets the
                   whole pipeline, the tests and the eval harness run with no
                   API key and no spend; its numbers are a floor, not a target.
"""
from __future__ import annotations

import math
import os
import time
import re
import unicodedata
import zlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from . import usage
from .cache import KVCache, make_key
from .config import CACHE_DIR, Settings, cohere_api_key


@dataclass
class Citation:
    start: int
    end: int
    text: str
    doc_ids: list


@dataclass
class Generation:
    text: str
    citations: list = field(default_factory=list)   # list[Citation]
    cached: bool = False


class Backend(Protocol):
    name: str
    cross_lingual: bool

    def embed(self, texts: list[str], input_type: str) -> np.ndarray: ...
    def rerank(self, query: str, docs: list[str], top_n: int) -> list[tuple[int, float]]: ...
    def generate(self, question: str, lang: str, documents: list[dict]) -> Generation: ...


# --------------------------------------------------------------------------- prompts

SYSTEM_PROMPT = {
    "en": (
        "You are PolicyPair, an assistant for Government of Canada policy analysts. "
        "Answer ONLY from the supplied policy excerpts. Be precise and concise (at most 6 sentences "
        "or a short list). Name the instrument and section number for each requirement you state "
        "(e.g. 'Directive on Automated Decision-Making, 6.3.5'). First check any assumption the "
        "question makes: if the excerpts contradict it, say so explicitly in your first sentence and "
        "state what the policy actually requires, then answer. If the excerpts do not answer the "
        "question, say so plainly instead of guessing. Answer in English."
    ),
    "fr": (
        "Vous êtes PolicyPair, un assistant pour les analystes des politiques du gouvernement du "
        "Canada. Répondez UNIQUEMENT à partir des extraits de politiques fournis. Soyez précis et "
        "concis (au plus 6 phrases ou une courte liste). Nommez l’instrument et le numéro de "
        "l’article pour chaque exigence mentionnée (p. ex. « Directive sur la prise de décisions "
        "automatisée, 6.3.5 »). Vérifiez d’abord toute hypothèse contenue dans la question : si les "
        "extraits la contredisent, dites-le explicitement dans votre première phrase et indiquez ce "
        "que la politique exige réellement, puis répondez. Si les extraits ne répondent pas à la "
        "question, dites-le clairement plutôt que de deviner. Répondez en français."
    ),
}


REWRITE_PROMPT = (
    "You prepare search queries for a library of Government of Canada policy instruments "
    "(Treasury Board policies, directives, standards and guides). Rewrite the user's question "
    "so it would match the wording of those instruments. Name the policy concepts the question "
    "involves, in the instruments' formal vocabulary: the category of information or data "
    "concerned, the kind of system or tool, the kind of decision or activity, and the official "
    "roles. Keep every specific detail of the question. Do not answer it. Return only JSON of "
    'the form {"en": "<English rewrite, at most two sentences>", '
    '"fr": "<French rewrite, at most two sentences>"}.'
)


def parse_rewrite(text: str, question: str, lang: str) -> dict:
    """{'en':..., 'fr':...}; falls back to the original question for anything missing."""
    import json as _json
    out = {}
    try:
        m = re.search(r"\{.*\}", text or "", re.S)
        data = _json.loads(m.group(0)) if m else {}
        for L in ("en", "fr"):
            v = data.get(L)
            if isinstance(v, str) and 3 <= len(v.strip()) <= 600:
                out[L] = v.strip()
    except (ValueError, AttributeError):
        pass
    out.setdefault(lang, question)
    out.setdefault("fr" if lang == "en" else "en", question)
    return out


# --------------------------------------------------------------------------- Cohere

class CohereBackend:
    name = "cohere"
    cross_lingual = True

    def __init__(self, settings: Settings, cache: KVCache | None = None, client=None):
        self.s = settings
        self.cache = cache or KVCache(CACHE_DIR / "cohere.sqlite")
        if client is None:
            key = cohere_api_key()
            if not key:
                raise RuntimeError("COHERE_API_KEY is not set (add it to .env)")
            import cohere
            client = cohere.ClientV2(api_key=key)
        self.client = client
        # Trial keys allow ~10 calls/min. PP_CALLS_PER_MIN pre-emptively throttles;
        # a 429 mentioning a trial key switches throttling on automatically.
        cpm = float(os.getenv("PP_CALLS_PER_MIN", "0") or 0)
        self.min_interval = 60.0 / cpm if cpm > 0 else 0.0
        self._last_call = 0.0
        self.sleep = time.sleep
        self.max_retries = 6

    def _call(self, fn, **kw):
        """Throttled API call with exponential backoff on HTTP 429."""
        for attempt in range(self.max_retries + 1):
            wait = self._last_call + self.min_interval - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self._last_call = time.monotonic()
            try:
                return fn(**kw)
            except Exception as e:  # cohere.errors.TooManyRequestsError, without importing it
                status = getattr(e, "status_code", None)
                body = str(getattr(e, "body", "")).lower()
                if status != 429 or attempt == self.max_retries or "/ month" in body:
                    raise                            # a monthly quota will not clear by waiting
                if "trial" in body and self.min_interval < 6.5:
                    self.min_interval = 6.5          # stay under 10 calls/min
                self.sleep(min(60.0, 6.5 * 2 ** attempt))

    # Embeddings are cached per text, so re-indexing or adding documents only
    # pays for new chunks.
    def embed(self, texts: list[str], input_type: str) -> np.ndarray:
        ns = f"embed:{self.s.embed_model}:{input_type}"
        keys = [make_key(t) for t in texts]
        hit = self.cache.get_many(ns, keys)
        todo = [(k, t) for k, t in zip(keys, texts) if k not in hit]
        todo = list(dict(todo).items())
        for i in range(0, len(todo), 96):           # API batch limit
            batch = todo[i:i + 96]
            resp = self._call(self.client.embed, model=self.s.embed_model, input_type=input_type,
                                     texts=[t for _, t in batch], embedding_types=["float"])
            vecs = resp.embeddings.float_
            bu = getattr(getattr(resp, "meta", None), "billed_units", None)
            usage.record("embed", self.s.embed_model, n_items=len(batch),
                         input_tokens=getattr(bu, "input_tokens", 0) or 0)
            new = {k: v for (k, _), v in zip(batch, vecs)}
            self.cache.put_many(ns, new)
            hit.update(new)
        return np.asarray([hit[k] for k in keys], dtype=np.float32)

    def rerank(self, query: str, docs: list[str], top_n: int) -> list[tuple[int, float]]:
        ns = f"rerank:{self.s.rerank_model}"
        key = make_key(query, docs, top_n)
        got = self.cache.get(ns, key)
        if got is None:
            resp = self._call(self.client.rerank, model=self.s.rerank_model, query=query, documents=docs,
                                      top_n=top_n)
            got = [[r.index, r.relevance_score] for r in resp.results]
            bu = getattr(getattr(resp, "meta", None), "billed_units", None)
            usage.record("rerank", self.s.rerank_model, n_items=len(docs),
                         search_units=getattr(bu, "search_units", 1) or 1)
            self.cache.put(ns, key, got)
        return [(int(i), float(s)) for i, s in got]

    def rewrite(self, question: str, lang: str) -> dict:
        ns = f"rewrite:{self.s.chat_model}"
        key = make_key(REWRITE_PROMPT, question)       # one call serves both languages
        got = self.cache.get(ns, key)
        if got is None:
            resp = self._call(
                self.client.chat, model=self.s.chat_model,
                messages=[{"role": "system", "content": REWRITE_PROMPT},
                          {"role": "user", "content": question}],
                response_format={"type": "json_object"}, temperature=0.0, seed=7,
            )
            text = "".join(getattr(c, "text", "") or "" for c in (resp.message.content or []))
            bu = getattr(getattr(resp, "usage", None), "billed_units", None)
            usage.record("rewrite", self.s.chat_model,
                         input_tokens=getattr(bu, "input_tokens", 0) or 0,
                         output_tokens=getattr(bu, "output_tokens", 0) or 0)
            got = parse_rewrite(text, question, lang)
            self.cache.put(ns, key, got)
        return got

    def generate(self, question: str, lang: str, documents: list[dict]) -> Generation:
        ns = f"chat:{self.s.chat_model}"
        key = make_key(SYSTEM_PROMPT[lang], question, documents)
        got = self.cache.get(ns, key)
        cached = got is not None
        if got is None:
            resp = self._call(
                self.client.chat,
                model=self.s.chat_model,
                messages=[{"role": "system", "content": SYSTEM_PROMPT[lang]},
                          {"role": "user", "content": question}],
                documents=[{"id": d["id"], "data": {"title": d["title"], "snippet": d["text"]}}
                           for d in documents],
                temperature=0.0, seed=7,
            )
            text = "".join(getattr(c, "text", "") or "" for c in (resp.message.content or []))
            cits = []
            for c in (resp.message.citations or []):
                ids = [getattr(src, "id", None) for src in (c.sources or [])]
                cits.append({"start": c.start, "end": c.end, "text": c.text,
                             "doc_ids": [i for i in ids if i]})
            got = {"text": text, "citations": cits}
            bu = getattr(getattr(resp, "usage", None), "billed_units", None)
            usage.record("chat", self.s.chat_model,
                         input_tokens=getattr(bu, "input_tokens", 0) or 0,
                         output_tokens=getattr(bu, "output_tokens", 0) or 0)
            self.cache.put(ns, key, got)
        return Generation(got["text"], [Citation(**c) for c in got["citations"]], cached)


# --------------------------------------------------------------------------- Offline

_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("""
a an and are as at be by for from has have in is it its of on or that the this to was were will with
which who what when where how does do must should can may not no any all each other their they
le la les un une des du de d l et ou en au aux est sont pour par sur dans que qui quoi quand où
comment doit doivent peut ce cet cette ces se sa son ses leur leurs il elle ils elles ne pas
""".split())


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _terms(s: str) -> list[str]:
    # crude light stemming: truncate to 6 chars so "automated"/"automatisée" share "automa"
    return [w[:6] for w in _WORD.findall(_fold(s)) if w not in _STOP and len(w) > 1]


def _ngrams(s: str, n: int = 4):
    s = " " + " ".join(_WORD.findall(_fold(s))) + " "
    return (s[i:i + n] for i in range(max(0, len(s) - n + 1)))


class OfflineBackend:
    name = "offline"
    cross_lingual = False
    DIM = 4096

    def embed(self, texts: list[str], input_type: str) -> np.ndarray:
        out = np.zeros((len(texts), self.DIM), dtype=np.float32)
        for r, t in enumerate(texts):
            for g, c in Counter(_ngrams(t)).items():
                h = zlib.crc32(g.encode()) % self.DIM
                out[r, h] += 1.0 + math.log(c)
            n = np.linalg.norm(out[r])
            if n:
                out[r] /= n
        return out

    def rerank(self, query: str, docs: list[str], top_n: int) -> list[tuple[int, float]]:
        q = set(_terms(query))
        toks = [_terms(d) for d in docs]
        N = len(docs)
        df = Counter(t for ts in toks for t in set(ts))
        avg = sum(map(len, toks)) / max(N, 1)
        scores = []
        for i, ts in enumerate(toks):
            tf = Counter(ts)
            s = 0.0
            for t in q:
                if t in tf:
                    idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                    s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(ts) / max(avg, 1)))
            scores.append((i, s))
        scores.sort(key=lambda x: -x[1])
        top = scores[:top_n]
        m = max((s for _, s in top), default=0) or 1.0
        return [(i, s / m) for i, s in top]

    def rewrite(self, question: str, lang: str) -> dict:
        return {"en": question, "fr": question}          # no-op offline

    def generate(self, question: str, lang: str, documents: list[dict]) -> Generation:
        """Extractive: best-overlapping sentence from each of the top 3 documents."""
        q = set(_terms(question))
        parts, cits, pos = [], [], 0
        for d in documents[:3]:
            body = d["text"].split("\n", 1)[-1]          # drop the heading-path line
            sents = [x.strip() for x in re.split(r"(?<=[.;:])\s+|\n", body) if len(x.strip()) > 30]
            if not sents:
                continue
            best = max(sents, key=lambda x: len(q & set(_terms(x))))
            if not q & set(_terms(best)):
                continue
            seg = best if best.endswith((".", ";", ":")) else best + "."
            cits.append(Citation(pos, pos + len(seg), seg, [d["id"]]))
            parts.append(seg)
            pos += len(seg) + 1
        if not parts:
            msg = {"en": "The provided excerpts do not answer this question.",
                   "fr": "Les extraits fournis ne répondent pas à cette question."}[lang]
            return Generation(msg, [])
        return Generation(" ".join(parts), cits)


def get_backend(kind: str = "auto", settings: Settings | None = None):
    from .config import settings as load_settings
    s = settings or load_settings()
    if kind == "demo":
        from .demo import DemoBackend
        return DemoBackend(s)
    if kind == "offline" or (kind == "auto" and not cohere_api_key()):
        return OfflineBackend()
    return CohereBackend(s)
