from collections import Counter

from policypair.backends import OfflineBackend
from policypair.evaluate import Gold, Spec, _jacc, load_questions, matches, run, to_markdown
from policypair.ingest import Chunk


def _chunk(**kw):
    base = dict(chunk_id="dadm:en:x", pair_id="dadm:x", doc_id="dadm", lang="en", title="t",
                heading_path=["h"], section_anchor="", clauses=[], label="l", url="u", text="")
    base.update(kw)
    return Chunk(**base)


def test_spec_parsing():
    assert Spec.parse("dadm:6.3.1") == Spec("dadm", clause="6.3.1")
    assert Spec.parse("genai#s09~must not input") == Spec("genai", anchor="s09", needle="must not input")
    assert Spec.parse("adm-scope#s05") == Spec("adm-scope", anchor="s05")


def test_clause_matching_is_hierarchical_and_doc_scoped():
    c = _chunk(clauses=["6.3.10", "6.3.11", "6.3.12"])
    assert matches(Spec("dadm", clause="6.3.12"), c, "")
    assert matches(Spec("dadm", clause="6.3"), c, "")             # parent section
    assert matches(Spec("dadm", clause="6.3.12.1"), c, "")        # sub-clause inside chunk
    assert not matches(Spec("dadm", clause="6.3.1"), c, "")       # 6.3.1 != 6.3.10
    assert not matches(Spec("psd", clause="6.3.12"), c, "")


def test_anchor_needle_matching_normalises_typography():
    c = _chunk(doc_id="genai", anchors=["s05"])
    assert matches(Spec("genai", anchor="s05", needle="higher-risk uses"), c, "Examples of higher‑risk uses")
    assert not matches(Spec("genai", anchor="s05", needle="low-risk"), c, "higher risk")
    assert not matches(Spec("genai", anchor="s09"), c, "")


def test_eval_set_shape():
    qs = load_questions()
    assert len(qs) == 60
    assert Counter(q["lang"] for q in qs) == {"en": 30, "fr": 30}
    pairs = Counter(q["pair"] for q in qs)
    assert set(pairs.values()) == {2}
    by = {}
    for q in qs:
        by.setdefault(q["pair"], []).append(q)
    for p, (a, b) in by.items():
        assert a["expected"] == b["expected"] and a["type"] == b["type"]
        assert a["question"] != b["question"]


def test_every_gold_label_resolves_to_a_real_section(chunks):
    gold = Gold(chunks)
    for q in load_questions():
        specs = [Spec.parse(s) for s in q["expected"]]
        assert not gold.unresolved(specs), (q["id"], gold.unresolved(specs))


def test_run_offline_smoke(chunks):
    qs = [q for q in load_questions() if q["pair"] in ("p08", "p22")]
    res = run(OfflineBackend(), questions=qs, chunks=chunks)
    s = res["summary"]
    assert s["overall"]["n"] == 4 and s["n_pairs"] == 2
    for k in ("hit@1", "hit@3", "hit@k", "mrr", "citation_hit", "citation_prec", "grounded"):
        assert 0.0 <= s["overall"][k] <= 1.0
    assert s["overall"]["grounded"] == 1.0
    assert s["agreement"]["answer_cosine"] is None       # offline is not cross-lingual
    assert "| hit@k |" in to_markdown(res)


def test_jaccard():
    assert _jacc([], []) == 1.0 and _jacc(["a"], ["b"]) == 0.0 and _jacc(["a", "b"], ["a"]) == 0.5


# ---------------------------------------------------------------- hard set scoring

import pytest

from policypair.config import EVAL_DIR
from policypair.evaluate import is_abstention, key_terms_ok


@pytest.mark.parametrize("text,n,want", [
    ("The provided excerpts do not specify a per diem rate.", 2, True),
    ("Les extraits fournis ne précisent pas l’indemnité quotidienne.", 1, True),
    ("Aucune information sur ce sujet ne figure dans les extraits.", 1, True),
    ("Treasury Board must approve a Level IV system.", 1, False),
    ("Le Conseil du Trésor doit approuver le système.", 2, False),
    ("Anything at all.", 0, True),                      # nothing cited = abstained
    ("I'm sorry, I couldn't find any information about meal per diems.", 2, True),
    ("Je n'ai pas trouvé d'information sur l'échelle salariale.", 2, True),
    ("Je suis désolé, je ne peux pas répondre à votre question.", 2, True),
])
def test_abstention_detection(text, n, want):
    assert is_abstention(text, n) is want


def test_key_terms_and_of_ors():
    groups = [["human"], ["deputy head", "administrateur général"]]
    assert key_terms_ok("A human makes the final decision; the Deputy Head approves.", groups)
    assert not key_terms_ok("A human makes the final decision.", groups)
    assert key_terms_ok("Les sociétés d’État sont visées.", [["société d'État", "sociétés d'État"]])
    assert key_terms_ok("anything", []) is None


def test_hard_set_shape_and_gold(chunks):
    qs = load_questions(EVAL_DIR / "hard_questions.jsonl")
    assert len(qs) == 48 and Counter(q["lang"] for q in qs) == {"en": 24, "fr": 24}
    types = Counter(q["type"] for q in qs if q["lang"] == "en")
    assert types == {"paraphrase": 10, "multihop": 5, "unanswerable": 5, "false_premise": 4}
    gold = Gold(chunks)
    for q in qs:
        assert q["answerable"] == bool(q["expected"]), q["id"]
        assert q["answerable"] == bool(q["must_mention"]) or q["type"] == "unanswerable"
        assert not gold.unresolved([Spec.parse(s) for s in q["expected"]]), q["id"]
