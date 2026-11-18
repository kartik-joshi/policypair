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
