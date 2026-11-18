from collections import Counter

import pytest

from policypair.ingest import (PairingError, clean_text, load_sources, pair_document, parse_tbs,
                               plan_groups)

TBS_PAGE = """<html><body><div id="ps-doc">
<details class="pol-sec"><summary><h2 id="cha1">1. Effective date</h2></summary>
<div class="pol-content"><ul class="pol-cla">
<li class="pol-cla" id="cla1.1"><span class="pol-cla-id">1.1</span>{a}</li>
<li class="pol-cla" id="cla1.2"><span class="pol-cla-id">1.2</span>{b}</li>
</ul></div></details>
<details class="pol-sec"><summary><h2 id="cha6">6. Requirements</h2></summary>
<div class="pol-content"><h3 id="sec6.1">6.1 Impact</h3><ul class="pol-cla">
<li class="pol-cla" id="cla6.1.1"><span class="pol-cla-id">6.1.1</span>{c}<sup id="fn1-rf"><a class="fn-lnk" href="#fn1">1</a></sup></li>
</ul></div></details></div></body></html>"""


def _src(tmp_path, en, fr):
    (tmp_path / "e.html").write_text(en, encoding="utf-8")
    (tmp_path / "f.html").write_text(fr, encoding="utf-8")
    return {"doc_id": "t", "kind": "tbs", "short": {"en": "T", "fr": "T"},
            "title": {"en": "Test", "fr": "Essai"},
            "url": {"en": "https://x/e", "fr": "https://x/f"}, "file": {"en": "e.html", "fr": "f.html"}}


def test_clean_text_whitespace_and_french_spacing():
    assert clean_text("a  b \n c ,d") == "a b c,d"
    # French typography keeps the space before a colon
    assert clean_text("ce qui suit :") == "ce qui suit :"


def test_parse_tbs_keeps_clause_ids_headings_and_strips_footnotes():
    blocks, _ = parse_tbs(TBS_PAGE.format(a="Starts.", b="Applies.", c="Do the AIA."))
    assert [b.clause for b in blocks] == ["1.1", "1.2", "6.1.1"]
    assert [t for _, t, _ in blocks[2].path] == ["6. Requirements", "6.1 Impact"]
    assert blocks[2].text == "6.1.1 Do the AIA."          # footnote marker removed


def test_pairing_shares_pair_ids_and_deep_links(tmp_path):
    src = _src(tmp_path, TBS_PAGE.format(a="Starts.", b="Applies.", c="Do it."),
               TBS_PAGE.format(a="Débute.", b="S’applique.", c="Faites-le."))
    chunks = pair_document(src, raw_dir=tmp_path)
    en = [c for c in chunks if c.lang == "en"]
    fr = [c for c in chunks if c.lang == "fr"]
    assert [c.pair_id for c in en] == [c.pair_id for c in fr]
    assert en[0].clauses == ["1.1", "1.2"] and en[0].label == "T 1.1–1.2"
    assert fr[-1].url == "https://x/f#cla6.1.1"
    assert fr[-1].heading_path == ["6. Requirements", "6.1 Impact"]
    assert "Essai" in fr[-1].embed_text and "6.1 Impact" in fr[-1].embed_text


def test_misaligned_translation_is_refused(tmp_path):
    en = TBS_PAGE.format(a="A.", b="B.", c="C.")
    fr = en.replace('<li class="pol-cla" id="cla1.2"><span class="pol-cla-id">1.2</span>B.</li>', "")
    with pytest.raises(PairingError):
        pair_document(_src(tmp_path, en, fr), raw_dir=tmp_path)


def test_plan_groups_respects_heading_boundaries_and_size():
    from policypair.ingest import Block
    blocks = [Block("x" * 400, [("a", "A", "")]), Block("y" * 400, [("a", "A", "")]),
              Block("z" * 400, [("a", "A", "")]), Block("w" * 10, [("b", "B", "")])]
    assert plan_groups(blocks, target=900) == [[0, 1], [2], [3]]


# ---------------------------------------------------------------- real corpus

def test_every_document_is_fully_paired(chunks):
    docs = {d["doc_id"] for d in load_sources()["documents"]}
    assert {c.doc_id for c in chunks} == docs
    by = Counter((c.doc_id, c.lang) for c in chunks)
    for d in docs:
        assert by[(d, "en")] == by[(d, "fr")] > 0
    pairs = Counter(c.pair_id for c in chunks)
    assert set(pairs.values()) == {2}


def test_chunks_are_clean_and_bounded(chunks):
    assert len({c.chunk_id for c in chunks}) == len(chunks)
    for c in chunks:
        assert c.text.strip() and len(c.text) < 2500, c.chunk_id
        assert "In this section" not in c.text and "Dans cette section" not in c.text
        assert c.heading_path, c.chunk_id
        assert c.url.startswith("https://")


def test_known_clause_is_retrievable_by_number(chunks):
    en = [c for c in chunks if c.doc_id == "dadm" and c.lang == "en" and "6.3.12" in c.clauses]
    fr = [c for c in chunks if c.doc_id == "dadm" and c.lang == "fr" and "6.3.12" in c.clauses]
    assert len(en) == len(fr) == 1
    assert "legal services" in en[0].text and "services juridiques" in fr[0].text
    assert en[0].url.endswith("doc-eng.aspx?id=32592#cla6.3.10")  # chunk starts at 6.3.10


def test_long_clauses_split_identically_in_both_languages(chunks):
    en = [c.clauses for c in chunks if c.doc_id == "dsd" and c.lang == "en"]
    fr = [c.clauses for c in chunks if c.doc_id == "dsd" and c.lang == "fr"]
    assert en == fr
    assert any(cl and cl[0].startswith("4.3.") for cl in en)    # 4.3 was split


def test_sources_manifest_records_urls_and_licence():
    s = load_sources()
    assert "Open Government Licence" in s["licence"]["name"]
    for d in s["documents"]:
        assert d["url"]["en"].startswith("https://") and d["url"]["fr"].startswith("https://")
        assert set(d["title"]) == {"en", "fr"}
