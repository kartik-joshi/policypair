import numpy as np
import pytest

from policypair.backends import Citation, Generation, OfflineBackend
from policypair.pipeline import PolicyPair, detect_lang


@pytest.fixture(scope="module")
def pp(chunks):
    from policypair.config import Settings
    return PolicyPair(chunks, OfflineBackend(), Settings())


@pytest.mark.parametrize("q,lang", [
    ("Who approves a Level IV system?", "en"),
    ("Qui approuve un système de niveau IV?", "fr"),
    ("Quand faut-il consulter les services juridiques?", "fr"),
    ("What does the directive say about recourse?", "en"),
])
def test_detect_lang(q, lang):
    assert detect_lang(q) == lang


def test_hits_are_in_question_language_and_carry_the_pair(pp):
    for lang, q in [("en", "consult legal services concept stage automation project"),
                    ("fr", "consulter les services juridiques dès l’étape de conception")]:
        hits = pp.retrieve(q, lang)
        assert hits and all(h.chunk.lang == lang for h in hits)
        assert all(h.other is not None and h.other.lang != lang for h in hits)
        assert all(h.other.pair_id == h.pair_id for h in hits)
        assert len({h.pair_id for h in hits}) == len(hits)       # collapsed by provision
        assert any("6.3.12" in h.chunk.clauses for h in hits)


def test_cross_lingual_backend_collapses_both_languages(chunks, settings):
    """With a cross-lingual embedder, an EN hit for a FR question is swapped to FR."""
    class XL(OfflineBackend):
        cross_lingual = True
        name = "xl"

        def embed(self, texts, input_type):
            # vector = "is this the 6.3.10 chunk (either language)?"
            return np.array([[1.0 if ("6.3.12" in t) else 0.0, 0.1] for t in texts]
                            if input_type == "search_document" else [[1.0, 0.0] for _ in texts])

    pp = PolicyPair(chunks, XL(), settings)
    hits = pp.search("n'importe quoi", "fr", k=5)
    top = hits[0]
    assert "6.3.12" in top.chunk.clauses and top.chunk.lang == "fr" and top.other.lang == "en"
    assert len({h.pair_id for h in hits}) == len(hits)


def test_answer_maps_citations_to_sections_and_renders_both_links(pp, monkeypatch):
    def fake_generate(question, lang, documents):
        ids = [documents[0]["id"], "not-a-real-chunk"]
        return Generation("Réponse.", [Citation(0, 8, "Réponse.", ids)])
    monkeypatch.setattr(pp.backend, "generate", fake_generate)
    a = pp.answer("Quand faut-il consulter les services juridiques?", "fr")
    assert len(a.cited) == 1 and a.cited[0].lang == "fr"   # unknown ids dropped
    out = a.render()
    assert "Réponse.[1]" in out
    cited = a.cited[0]
    other = pp.pairs[cited.pair_id]["en"]
    assert cited.url in out and f"(EN: {other.url})" in out
    assert "/fr/" in cited.url or "doc-fra" in cited.url


def test_offline_answer_only_cites_supplied_evidence(pp):
    a = pp.answer("Can public servants input personal information into public generative AI tools?", "en")
    supplied = {h.chunk.chunk_id for h in a.hits}
    assert a.cited and all(c.chunk_id in supplied for c in a.cited)
    assert any(c.doc_id == "genai" for c in a.cited)


# ---------------------------------------------------------------- evidence diversity

from policypair.ingest import Chunk
from policypair.pipeline import Hit, diversify, section_key


def _hit(doc, anchors=(), clauses=(), n=0):
    c = Chunk(chunk_id=f"{doc}:en:{n}", pair_id=f"{doc}:{n}", doc_id=doc, lang="en", title="t",
              heading_path=["h"], section_anchor="", clauses=list(clauses), label="l", url="u",
              text="x", anchors=list(anchors))
    return Hit(c.pair_id, c, None, 0.0)


def test_section_key_uses_clause_prefix_or_innermost_heading():
    assert section_key(_hit("dadm", ["cha6", "sec6.3"], ["6.3.10", "6.3.11"]).chunk) == "dadm 6.3"
    assert section_key(_hit("genai", ["s24"]).chunk) == "genai s24"
    assert section_key(_hit("genai", ["s07", "s11", "s14"]).chunk) == "genai s14"


def test_diversify_caps_a_crowding_section_and_keeps_order():
    faq = [_hit("genai", ["s24"], n=i) for i in range(4)]
    qual = _hit("genai", ["s14"], n=10)
    priv = _hit("genai", ["s09"], n=11)
    hits = faq + [qual, priv]                       # rerank order: 4 FAQ chunks first
    out = diversify(hits, k=4, cap=2)
    assert [h.chunk.chunk_id for h in out] == ["genai:en:0", "genai:en:1", "genai:en:10", "genai:en:11"]
    assert diversify(hits, k=4, cap=0) == hits[:4]  # cap disabled


def test_diversify_backfills_when_too_few_sections():
    faq = [_hit("genai", ["s24"], n=i) for i in range(5)]
    out = diversify(faq, k=4, cap=2)
    assert len(out) == 4 and [h.chunk.chunk_id for h in out] == [f"genai:en:{i}" for i in range(4)]


def test_prompts_ask_to_check_premises_in_both_languages():
    from policypair.backends import SYSTEM_PROMPT
    assert "assumption" in SYSTEM_PROMPT["en"] and "contradict" in SYSTEM_PROMPT["en"]
    assert "hypothèse" in SYSTEM_PROMPT["fr"] and "contredisent" in SYSTEM_PROMPT["fr"]


def test_rewrite_widens_search_and_reaches_the_reranker(chunks):
    """A query with no lexical overlap finds nothing; its rewrite does. Each chunk keeps its
    best score across the original question and the rewrites."""
    from dataclasses import replace
    from policypair.config import Settings
    seen = {}

    class RW(OfflineBackend):
        def rewrite(self, question, lang):
            return {"en": "consult legal services concept stage automation project",
                    "fr": "consulter les services juridiques dès l’étape de conception"}

        def rerank(self, query, docs, top_n):
            seen["query"] = query
            return super().rerank(query, docs, top_n)

    pp = PolicyPair(chunks, RW(), replace(Settings(), query_rewrite=True))
    a = pp.answer("zzz qqq xyzzy", "en")
    assert a.rewrite and a.rewrite["en"].startswith("consult legal")
    assert any("6.3.12" in h.chunk.clauses for h in a.hits)
    assert seen["query"] == "zzz qqq xyzzy\nconsult legal services concept stage automation project"
    pp_off = PolicyPair(chunks, RW(), Settings())                     # disabled by default
    assert pp_off.answer("zzz qqq xyzzy", "en").rewrite is None
