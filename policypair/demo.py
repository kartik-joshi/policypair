"""Keyless demo: replay recorded Cohere responses for the example questions.

    python -m policypair.demo        # re-record data/demo/recorded.json from the local cache

The recording holds the exact API responses (query embedding, rerank order, cited
answer) for EXAMPLES, keyed by the same hashes the live cache uses. If the prompt,
corpus or models change, the hashes stop matching and the demo says so instead of
showing a stale answer. Questions that were not recorded are refused, never faked.
"""
from __future__ import annotations

import json

from .backends import CohereBackend
from .cache import KVCache
from .config import DATA, EVAL_DIR, Settings

RECORDED = DATA / "demo" / "recorded.json"
# Direct, false premise, privacy rule, out of corpus, cross-instrument, procedural.
EXAMPLES = ["p09", "h21", "p22", "h16", "p21", "p08"]


class NotRecorded(RuntimeError):
    """The demo has no recorded response for this request."""


class _NoNetwork:
    def _refuse(self, **_):
        raise NotRecorded("no recorded response")

    embed = rerank = chat = _refuse


def example_questions() -> dict:
    from .evaluate import load_questions
    rows = {}
    for name in ("questions.jsonl", "hard_questions.jsonl"):
        path = EVAL_DIR / name
        for q in load_questions(path) if path.exists() else []:
            rows[(q["pair"], q["lang"])] = q["question"]
    return {lang: [{"pair": p, "question": rows[(p, lang)]} for p in EXAMPLES if (p, lang) in rows]
            for lang in ("en", "fr")}


class DemoBackend(CohereBackend):
    """CohereBackend with a read-only recording in place of the network."""

    def __init__(self, settings: Settings, path=RECORDED):
        cache = KVCache(":memory:")
        for ns, items in json.loads(path.read_text(encoding="utf-8")).items():
            cache.put_many(ns, items)
        super().__init__(settings, cache=cache, client=_NoNetwork())
        self.demo = True


class _Recorder(KVCache):
    """Reads through to the real cache and remembers what was used."""

    def __init__(self, inner: KVCache):
        super().__init__(":memory:")
        self.inner, self.used = inner, {}

    def get(self, ns, key):
        v = self.inner.get(ns, key)
        if v is not None:
            self.used.setdefault(ns, {})[key] = v
        return v

    def get_many(self, ns, keys):
        got = self.inner.get_many(ns, keys)
        self.used.setdefault(ns, {}).update(got)
        return got


def record(path=RECORDED) -> int:
    from .config import CACHE_DIR, settings
    from .ingest import load_chunks
    from .pipeline import PolicyPair
    s = settings()
    rec = _Recorder(KVCache(CACHE_DIR / "cohere.sqlite"))
    pp = PolicyPair(load_chunks(), CohereBackend(s, cache=rec, client=_NoNetwork()), s)
    n = 0
    for lang, qs in example_questions().items():
        for q in qs:
            pp.answer(q["question"], lang)
            n += 1
    # 7 significant digits is full float32 precision.
    used = {ns: {k: [float(f"{x:.7g}") for x in v] if ns.startswith("embed:") else v
                 for k, v in items.items()} for ns, items in rec.used.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(used, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return n


if __name__ == "__main__":
    print(f"recorded {record()} example answers -> {RECORDED.name} ({RECORDED.stat().st_size / 1e3:.0f} kB)")
