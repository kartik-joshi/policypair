"""Cohere backend tested against a fake client: caching, batching, usage, citations.
No network, no key required."""
import json
from types import SimpleNamespace as NS

import numpy as np
import pytest

from policypair import usage
from policypair.backends import CohereBackend, OfflineBackend
from policypair.cache import KVCache
from policypair.config import Settings, mask


class FakeClient:
    def __init__(self):
        self.calls = {"embed": 0, "rerank": 0, "chat": 0}
        self.batch_sizes = []

    def embed(self, model, input_type, texts, embedding_types):
        self.calls["embed"] += 1
        self.batch_sizes.append(len(texts))
        vecs = [[float(len(t)), 1.0, 0.0] for t in texts]
        return NS(embeddings=NS(float_=vecs),
                  meta=NS(billed_units=NS(input_tokens=sum(len(t.split()) for t in texts))))

    def rerank(self, model, query, documents, top_n):
        self.calls["rerank"] += 1
        res = [NS(index=i, relevance_score=1.0 / (i + 1)) for i in range(len(documents))][:top_n]
        return NS(results=res, meta=NS(billed_units=NS(search_units=1)))

    def chat(self, model, messages, documents, temperature, seed):
        self.calls["chat"] += 1
        assert messages[0]["role"] == "system"
        text = "Consult legal services from the concept stage."
        cit = NS(start=0, end=len(text), text=text,
                 sources=[NS(type="document", id=documents[0]["id"], document={})])
        return NS(message=NS(content=[NS(type="text", text=text)], citations=[cit]),
                  usage=NS(billed_units=NS(input_tokens=1200, output_tokens=40)))


@pytest.fixture
def be(tmp_path):
    return CohereBackend(Settings(), cache=KVCache(tmp_path / "c.sqlite"), client=FakeClient())


def test_embeddings_are_cached_and_batched(be, isolated_ledger):
    texts = [f"text {i}" for i in range(200)]
    v1 = be.embed(texts, "search_document")
    assert v1.shape == (200, 3)
    assert be.client.batch_sizes == [96, 96, 8]
    v2 = be.embed(texts + ["new one"], "search_document")
    assert be.client.calls["embed"] == 4               # only the new text was sent
    assert np.allclose(v1, v2[:200])
    # input_type is part of the cache key
    be.embed(["text 0"], "search_query")
    assert be.client.calls["embed"] == 5
    rows = [json.loads(l) for l in isolated_ledger.read_text().splitlines()]
    assert [r["kind"] for r in rows] == ["embed"] * 5


def test_duplicate_texts_sent_once(be):
    be.embed(["same", "same", "same"], "search_document")
    assert be.client.batch_sizes == [1]


def test_rerank_and_chat_are_cached(be):
    docs = ["a", "b", "c"]
    assert be.rerank("q", docs, 2) == [(0, 1.0), (1, 0.5)]
    be.rerank("q", docs, 2)
    assert be.client.calls["rerank"] == 1
    d = [{"id": "dadm:en:6.3.10-6.3.13", "title": "DADM 6.3.10", "text": "..."}]
    g1 = be.generate("When to consult legal?", "en", d)
    g2 = be.generate("When to consult legal?", "en", d)
    assert be.client.calls["chat"] == 1 and not g1.cached and g2.cached
    assert g2.citations[0].doc_ids == ["dadm:en:6.3.10-6.3.13"]
    # language is part of the key (different system prompt)
    be.generate("When to consult legal?", "fr", d)
    assert be.client.calls["chat"] == 2


def test_cost_summary(settings, isolated_ledger):
    usage.record("embed", "m", input_tokens=1_000_000)
    usage.record("rerank", "m", search_units=10)
    usage.record("chat", "m", input_tokens=100_000, output_tokens=10_000)
    s = usage.summarize(settings)
    assert s["cost_usd"] == {"embed": 0.12, "rerank": 0.02, "chat": 0.35, "rewrite": 0.0}
    assert s["total_usd"] == pytest.approx(0.49)


def test_missing_key_is_reported_without_leaking(monkeypatch):
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    monkeypatch.delenv("CO_API_KEY", raising=False)
    monkeypatch.setattr("policypair.backends.cohere_api_key", lambda: None)
    with pytest.raises(RuntimeError, match="COHERE_API_KEY is not set"):
        CohereBackend(Settings(), cache=KVCache(":memory:"))
    assert mask("abc123secret") == "<set, 12 chars>" and "abc" not in mask("abc123secret")


def test_offline_backend_is_deterministic_and_normalised():
    ob = OfflineBackend()
    a = ob.embed(["Directive on Automated Decision-Making", ""], "search_document")
    b = ob.embed(["Directive on Automated Decision-Making", ""], "search_query")
    assert np.allclose(a, b)
    assert np.isclose(np.linalg.norm(a[0]), 1.0) and np.linalg.norm(a[1]) == 0
    r = ob.rerank("legal services concept stage",
                  ["Consult legal services from the concept stage.", "Publish on the portal."], 2)
    assert r[0][0] == 0 and r[0][1] == 1.0


class RateLimited(Exception):
    def __init__(self):
        self.status_code = 429
        self.body = {"message": "You are using a Trial key, which is limited to 10 API calls / minute."}


def test_429_is_retried_with_backoff_and_enables_trial_throttle(be):
    fails = {"n": 2}
    real = be.client.rerank

    def flaky(**kw):
        if fails["n"]:
            fails["n"] -= 1
            raise RateLimited()
        return real(**kw)

    be.client.rerank = flaky
    slept = []
    be.sleep = slept.append
    assert be.rerank("q", ["a", "b"], 1) == [(0, 1.0)]
    assert be.client.calls["rerank"] == 1
    assert be.min_interval == 6.5                   # switched to trial-safe pacing
    assert slept[:1] == [6.5] and 13.0 in slept      # exponential backoff


def test_non_429_errors_are_not_retried(be):
    def boom(**kw):
        raise ValueError("bad request")
    be.client.rerank = boom
    be.sleep = lambda s: None
    with pytest.raises(ValueError):
        be.rerank("q", ["a"], 1)


# ---------------------------------------------------------------- query rewriting

from policypair.backends import REWRITE_PROMPT, parse_rewrite


def test_parse_rewrite_valid_wrapped_and_fallback():
    assert parse_rewrite('{"en": "Personal information in AI tools?", "fr": "Renseignements personnels?"}',
                         "q", "en") == {"en": "Personal information in AI tools?", "fr": "Renseignements personnels?"}
    assert parse_rewrite('Sure! {"en": "A b c", "fr": "D e f"} done', "q", "fr") == {"en": "A b c", "fr": "D e f"}
    assert parse_rewrite("not json", "orig q", "fr") == {"fr": "orig q", "en": "orig q"}
    assert parse_rewrite('{"en": "ok text", "fr": ""}', "orig", "en") == {"en": "ok text", "fr": "orig"}
    assert parse_rewrite('{"en": "' + "x" * 700 + '"}', "orig", "en")["en"] == "orig"   # overlong rejected


class RewriteClient(FakeClient):
    def chat(self, model, messages, temperature, seed, documents=None, response_format=None):
        self.calls["chat"] += 1
        if response_format:                         # the rewrite call
            assert messages[0]["content"] == REWRITE_PROMPT
            t = '{"en": "Use of personal information in generative AI tools", "fr": "Utilisation de renseignements personnels"}'
            return NS(message=NS(content=[NS(type="text", text=t)], citations=[]),
                      usage=NS(billed_units=NS(input_tokens=90, output_tokens=25)))
        return super().chat(model, messages, documents, temperature, seed)


def test_cohere_rewrite_is_cached_once_for_both_languages(tmp_path, isolated_ledger):
    be = CohereBackend(Settings(), cache=KVCache(tmp_path / "c.sqlite"), client=RewriteClient())
    r1 = be.rewrite("Can I paste a client file into ChatGPT?", "en")
    r2 = be.rewrite("Can I paste a client file into ChatGPT?", "fr")
    assert r1 == r2 and r1["fr"].startswith("Utilisation")
    assert be.client.calls["chat"] == 1
    assert '"kind": "rewrite"' in isolated_ledger.read_text()
