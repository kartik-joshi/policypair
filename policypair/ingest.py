"""HTML -> clean, heading-aware, EN/FR-paired chunks.

Pipeline
  1. parse_blocks(): walk one page in document order and emit small "blocks"
     (a policy clause, a paragraph, a definition, a table row), each tagged
     with its heading path and, for TBS instruments, its clause number.
  2. plan_groups(): on the ENGLISH blocks, greedily merge consecutive blocks
     that share a heading path into chunks of ~TARGET_CHARS.
  3. The same grouping (by block index) is applied to the FRENCH blocks, so
     chunk N in EN and chunk N in FR cover exactly the same provisions and
     share one language-independent `pair_id`.

The TBS policy pages and the Canada.ca guides are published as parallel
texts (identical clause ids / heading order), which is what makes 3 safe;
pair_document() verifies this and refuses to pair silently on mismatch.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

from .config import CHUNKS_FILE, PROCESSED_DIR, RAW_DIR, SOURCES_FILE

ALIGN_FILE = PROCESSED_DIR / "glossary_alignment.json"

TARGET_CHARS = 900          # soft cap per chunk (EN chars)
BLOCK_TAGS = {"p", "li", "dt", "dd", "tr", "summary", "h5", "h6", "blockquote", "pre", "figcaption"}
HEADING_TAGS = {"h2": 1, "h3": 2, "h4": 3}
# Navigation / boilerplate sections on Canada.ca pages (matched on the EN title).
SKIP_SECTIONS_EN = {"on this page", "page details", "related links", "contact us", "footnotes"}
SKIP_SECTION_IDS_TBS = {"fn"}


# --------------------------------------------------------------------------- cleaning

def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    s = s.replace(" ", " ").replace(" ", " ").replace("​", "")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.)\]])", r"\1", s)            # "word ," -> "word," (keeps French " :" and " ;")
    s = re.sub(r"([(\[])\s+", r"\1", s)
    return s


def _strip_noise(root: Tag) -> None:
    for sup in root.select("sup"):
        if sup.find("a", class_="fn-lnk") or sup.get("id", "").startswith("fn"):
            sup.decompose()
    for summ in root.find_all("summary"):
        if clean_text(summ.get_text()).lower() in {"in this section", "dans cette section", "on this page", "sur cette page"}:
            summ.parent.decompose()
    for sel in ["script", "style", "nav", ".pagedetails", "section.pagedetails",
                ".gc-prtts", ".mwsbodytext.datemod", "dl#wb-dtmd", ".fn-rtn"]:
        for el in root.select(sel):
            el.decompose()


def _text(el: Tag) -> str:
    return clean_text(el.get_text(" ", strip=True))


# --------------------------------------------------------------------------- blocks

@dataclass
class Block:
    text: str
    path: list            # [(anchor, title), ...] outermost first
    clause: str | None = None
    prefix: str = ""      # e.g. table header row, prepended once per chunk
    is_def: bool = False  # glossary entry (<dt>/<dd>): order differs between EN and FR
    unpaired: bool = False


def _cells(tr: Tag) -> list[str]:
    return [clean_text(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"], recursive=False)]


def _row_text(tr: Tag) -> str:
    return " | ".join(c for c in _cells(tr) if c)


_SAME_AS = re.compile(r"^(?:same as|identique au|identique à|même que(?: le)?)\s+(?:level|niveau)\s+([IV]+)\.?$", re.I)


def keyed_row(header: list[str], cells: list[str]) -> str | None:
    """Render a table row with its column names inline, resolving 'Same as level I':
         'Approval … (section 6.3.14) — Level I: Assistant deputy minister …;
          Level II: Assistant deputy minister … (same as Level I); Level III: Deputy head;
          Level IV: Treasury Board'
    Pipe-joined rows made the model count cells back to a distant header and misread
    which level a value belongs to. Returns None if the row does not line up."""
    if not header or len(header) != len(cells):
        return None
    by_level = {}
    for h, v in zip(header, cells):
        m = re.search(r"\b(?:level|niveau)\s+([IV]+)\b", h, re.I)
        if m:
            by_level[m.group(1).upper()] = (h, v)
    parts = []
    for h, v in zip(header[1:], cells[1:]):
        if not v:
            continue
        m = _SAME_AS.match(v)
        if (m and m.group(1).upper() in by_level and not _SAME_AS.match(by_level[m.group(1).upper()][1])
                and len(by_level[m.group(1).upper()][1]) <= 200):   # inline short refs only
            ref_h, ref_v = by_level[m.group(1).upper()]
            v = f"{ref_v} ({v})"
        parts.append(f"{h}: {v}")
    return f"{cells[0]} — " + "; ".join(parts) if parts else None


SPLIT_CHARS = 1200         # a TBS clause longer than this is split into its sub-clauses
SPLIT_ATTR = "data-pp-split"


def _is_inside_block(el: Tag, stop: Tag) -> bool:
    for p in el.parents:
        if p is stop:
            return False
        if isinstance(p, Tag) and p.name in BLOCK_TAGS and not p.has_attr(SPLIT_ATTR):
            return True
    return False


def _clause_id(li: Tag) -> str:
    cid = li.find("span", class_="pol-cla-id")
    return clean_text(cid.get_text()) if cid else li.get("id", "").replace("cla", "")


def _lead_text(li: Tag) -> str:
    """Text of a clause without its nested sub-clause list."""
    parts = []
    for ch in li.children:
        if isinstance(ch, Tag) and (ch.name in ("h2", "h3", "h4", "h5", "h6", "ul", "ol")
                                    or ch.find("li", class_="pol-cla")):
            continue
        parts.append(ch.get_text(" ", strip=True) if isinstance(ch, Tag) else str(ch))
    return clean_text(" ".join(parts))


def _mark_splits(root: Tag, split_ids: set[str] | None) -> set[str]:
    """Mark long clauses for splitting. With split_ids given (from the EN page),
    mark exactly those, so EN and FR are split identically."""
    marked = set()
    for li in root.select("li.pol-cla"):
        cid = _clause_id(li)
        has_kids = li.find("li", class_="pol-cla") is not None
        if split_ids is None:
            do = has_kids and len(_text(li)) > SPLIT_CHARS
        else:
            do = cid in split_ids
        if do:
            li[SPLIT_ATTR] = "1"
            marked.add(cid)
    return marked


def _ancestor_leads(li: Tag, stop: Tag) -> str:
    leads = []
    for p in li.parents:
        if p is stop:
            break
        if isinstance(p, Tag) and p.has_attr(SPLIT_ATTR):
            leads.append(_lead_text(p))
    return " … ".join(reversed(leads))


def _walk_blocks(container: Tag, path: list, out: list, *, heading_base: int = 0,
                 anchor_for=None) -> None:
    """Emit blocks under `container`, updating the heading path on h2/h3/h4."""
    path = list(path)
    for el in container.descendants:
        if not isinstance(el, Tag):
            continue
        if el.name in HEADING_TAGS and not _is_inside_block(el, container):
            level = HEADING_TAGS[el.name] - heading_base
            if level < 1:
                continue
            title = _text(el)
            anchor = anchor_for(el) if anchor_for else (el.get("id") or None)
            path = path[: level - 1] + [(anchor, title, el.get("id") or "")]
            continue
        if el.name not in BLOCK_TAGS or _is_inside_block(el, container):
            continue
        if el.has_attr(SPLIT_ATTR):
            continue  # its lead text becomes the prefix of its sub-clauses
        if el.name == "tr":
            table = el.find_parent("table")
            rows = table.find_all("tr")
            if el is rows[0] and (el.find("th") or table.find("thead")):
                continue  # header row becomes the prefix
            has_header = bool(rows[0].find("th") or table.find("thead"))
            keyed = keyed_row(_cells(rows[0]), _cells(el)) if has_header else None
            if keyed:
                out.append(Block(keyed, list(path)))
            else:
                txt = _row_text(el)
                if txt:
                    out.append(Block(txt, list(path), prefix=_row_text(rows[0]) if has_header else ""))
            continue
        if el.name == "dd":
            continue  # merged into its <dt>
        if el.name == "dt":
            dd = el.find_next_sibling("dd")
            txt = _text(el) + (": " + _text(dd) if dd else "")
            out.append(Block(txt, list(path), is_def=True))
            continue
        txt = _text(el)
        if txt:
            clause, prefix = None, ""
            if el.name == "li" and "pol-cla" in (el.get("class") or []):
                clause = _clause_id(el)
                prefix = _ancestor_leads(el, container)
            out.append(Block(txt, list(path), clause=clause, prefix=prefix))


def parse_tbs(html: str, split_ids: set[str] | None = None) -> tuple[list[Block], set[str]]:
    """TBS policy-suite page. Returns (blocks, ids of clauses that were split)."""
    soup = BeautifulSoup(html, "lxml")
    doc = soup.find(id="ps-doc")
    if doc is None:
        raise ValueError("not a TBS policy-suite page (no #ps-doc)")
    _strip_noise(doc)
    marked = _mark_splits(doc, split_ids)
    blocks: list[Block] = []
    for sec in doc.select("details.pol-sec"):
        h2 = sec.find("h2")
        sid = h2.get("id") if h2 else None
        if sid in SKIP_SECTION_IDS_TBS:
            continue
        path = [(sid, _text(h2), sid or "")]
        content = sec.find(class_="pol-content") or sec
        _walk_blocks(content, path, blocks)
    return blocks, marked


def parse_canada(html: str, skip_positions: set[int] | None = None) -> tuple[list[Block], set[int]]:
    """Canada.ca guide. Headings get positional anchors (s01, s02, ...) so that
    EN and FR anchors line up. Returns (blocks, skipped h2 positions)."""
    soup = BeautifulSoup(html, "lxml")
    main = soup.find("main")
    _strip_noise(main)
    headings = [h for h in main.find_all(list(HEADING_TAGS)) if not _is_inside_block(h, main)]
    pos = {id(h): i for i, h in enumerate(headings, 1)}
    computed_skip = set()
    for h in headings:
        if h.name == "h2" and _text(h).lower() in SKIP_SECTIONS_EN:
            computed_skip.add(pos[id(h)])
    skip = computed_skip if skip_positions is None else skip_positions

    blocks: list[Block] = []
    _walk_blocks(main, [], blocks, anchor_for=lambda h: f"s{pos[id(h)]:02d}")
    # Drop blocks before the first h2 (title, intro banner, date) and in skipped sections.
    kept = []
    for b in blocks:
        if not b.path:
            continue
        top = int(b.path[0][0][1:])
        if top in skip:
            continue
        kept.append(b)
    return kept, computed_skip


# --------------------------------------------------------------------------- grouping

def plan_groups(blocks: list[Block], target: int = TARGET_CHARS) -> list[list[int]]:
    """Greedy grouping of consecutive blocks sharing the same heading path."""
    groups: list[list[int]] = []
    cur: list[int] = []
    cur_len = 0
    cur_key = None
    for i, b in enumerate(blocks):
        key = (tuple(p[0] for p in b.path), b.prefix)
        if cur and (key != cur_key or cur_len + len(b.text) > target or b.unpaired
                    or blocks[cur[-1]].unpaired):
            groups.append(cur)
            cur, cur_len = [], 0
        cur.append(i)
        cur_len += len(b.text) + 1
        cur_key = key
    if cur:
        groups.append(cur)
    return groups


@dataclass
class Chunk:
    chunk_id: str          # "{doc}:{lang}:{anchor}"
    pair_id: str           # "{doc}:{anchor}" — identical for the EN and FR chunk
    doc_id: str
    lang: str
    title: str             # document title in this language
    heading_path: list     # section titles in this language
    section_anchor: str    # anchor of the innermost heading
    clauses: list          # TBS clause numbers covered (may be empty)
    label: str             # human citation label, e.g. "DADM 6.3.1–6.3.3"
    url: str               # deep link into the source page
    text: str              # chunk body (cleaned)
    anchors: list = field(default_factory=list)  # heading anchors outermost-first (cha6, sec6.3 / s05, s06)
    embed_text: str = field(default="")  # title + headings + body, used for embeddings


def _anchor_for_group(doc_id: str, blocks: list[Block], idxs: list[int]) -> tuple[str, list[str]]:
    clauses = [blocks[i].clause for i in idxs if blocks[i].clause]
    sec_anchor = next((p[0] for p in reversed(blocks[idxs[0]].path) if p[0]), "root")
    if clauses:
        anchor = clauses[0] if len(clauses) == 1 else f"{clauses[0]}-{clauses[-1]}"
    else:
        anchor = f"{sec_anchor}.p{idxs[0]}"
    return anchor, clauses


def _label(src: dict, lang: str, blocks: list[Block], idxs: list[int], clauses: list[str]) -> str:
    short = src["short"][lang]
    if clauses:
        rng = clauses[0] if len(clauses) == 1 else f"{clauses[0]}–{clauses[-1]}"
        return f"{short} {rng}"
    path = blocks[idxs[0]].path
    titles = [p[1] for p in path]
    base = f"{short} — {titles[-1]}" if titles else short
    if src["kind"] == "tbs" and (blocks[idxs[0]].path[0][0] or "").startswith("app"):
        # Appendices are split into several chunks: name EVERY row/term covered, so a
        # citation never points at the wrong row (e.g. approval vs human involvement).
        names = [re.split(r" — | \| |: ", blocks[i].text, maxsplit=1)[0].strip() for i in idxs]
        names = [n if len(n) <= 60 else n[:57] + "…" for n in names]
        shown = "; ".join(names[:4]) + (f"; +{len(names) - 4}" if len(names) > 4 else "")
        base += f" ({shown})"
    return base


def build_chunks(src: dict, lang: str, blocks: list[Block], groups: list[list[int]]) -> list[Chunk]:
    chunks = []
    seen = {}
    for idxs in groups:
        anchor, clauses = _anchor_for_group(src["doc_id"], blocks, idxs)
        # Disambiguate (rare) duplicate anchors deterministically.
        n = seen.get(anchor, 0)
        seen[anchor] = n + 1
        if n:
            anchor = f"{anchor}~{n}"
        first = blocks[idxs[0]]
        prefix = first.prefix
        body = "\n".join(blocks[i].text for i in idxs)
        if prefix:
            body = prefix + "\n" + body
        heading_path = [p[1] for p in first.path]
        sec_anchor = next((p[0] for p in reversed(first.path) if p[0]), "")
        html_id = next((p[2] for p in reversed(first.path) if p[2]), "")
        if src["kind"] == "tbs" and clauses:
            frag = f"#cla{clauses[0]}"
        else:
            frag = f"#{html_id}" if html_id else ""
        label = _label(src, lang, blocks, idxs, clauses)
        title = src["title"][lang]
        c = Chunk(
            chunk_id=f"{src['doc_id']}:{lang}:{anchor}",
            pair_id=(f"{src['doc_id']}:{lang}:{anchor}" if first.unpaired
                     else f"{src['doc_id']}:{anchor}"),
            doc_id=src["doc_id"], lang=lang, title=title,
            heading_path=heading_path, section_anchor=sec_anchor or "",
            clauses=clauses, label=label, url=src["url"][lang] + frag, text=body,
            anchors=[p[0] for p in first.path if p[0]],
        )
        c.embed_text = f"{title}\n{' > '.join(heading_path)}\n\n{body}"
        chunks.append(c)
    return chunks


class PairingError(ValueError):
    pass


def definition_runs(blocks: list[Block]) -> list[tuple[int, int]]:
    """(start, end) of each run of consecutive glossary entries under one heading."""
    runs, i = [], 0
    while i < len(blocks):
        if blocks[i].is_def:
            j = i
            key = [p[0] for p in blocks[i].path]
            while j < len(blocks) and blocks[j].is_def and [p[0] for p in blocks[j].path] == key:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    return runs


def load_alignment(path: Path = ALIGN_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def align_definitions(doc_id: str, en: list[Block], fr: list[Block], alignment: dict) -> list[Block]:
    """Reorder FR glossary entries to match EN using the reviewed alignment.
    Glossaries are alphabetised per language, so position is NOT a valid pairing;
    without an alignment the entries are left unpaired rather than mispaired."""
    fr = list(fr)
    doc_al = alignment.get(doc_id, {})
    for start, end in definition_runs(en):
        perm = doc_al.get(str(start), {}).get("perm")
        if perm is not None and sorted(perm) == list(range(end - start)):
            fr[start:end] = [fr[start + p] for p in perm]
        else:
            for k in range(start, end):
                en[k].unpaired = True
                fr[k] = Block(**{**asdict(fr[k]), "unpaired": True})
    return fr


def parse_pair(src: dict, raw_dir: Path = RAW_DIR) -> tuple[list[Block], list[Block]]:
    html = {lang: (raw_dir / src["file"][lang]).read_text(encoding="utf-8") for lang in ("en", "fr")}
    if src["kind"] == "tbs":
        en, splits = parse_tbs(html["en"])
        fr, _ = parse_tbs(html["fr"], split_ids=splits)
        blocks = {"en": en, "fr": fr}
    else:
        en, skip = parse_canada(html["en"])
        fr, _ = parse_canada(html["fr"], skip_positions=skip)
        blocks = {"en": en, "fr": fr}
    return blocks["en"], blocks["fr"]


def pair_document(src: dict, raw_dir: Path = RAW_DIR, target: int = TARGET_CHARS,
                  alignment: dict | None = None) -> list[Chunk]:
    en, fr = parse_pair(src, raw_dir)
    if len(en) != len(fr):
        raise PairingError(f"{src['doc_id']}: {len(en)} EN blocks vs {len(fr)} FR blocks")
    for i, (a, b) in enumerate(zip(en, fr)):
        if a.clause != b.clause or [x[0] for x in a.path] != [x[0] for x in b.path]:
            raise PairingError(f"{src['doc_id']}: block {i} misaligned ({a.clause}/{b.clause})")
        if a.is_def != b.is_def:
            raise PairingError(f"{src['doc_id']}: block {i} glossary/non-glossary mismatch")
    fr = align_definitions(src["doc_id"], en, fr, load_alignment() if alignment is None else alignment)

    groups = plan_groups(en, target)            # decided on EN, reused for FR
    return build_chunks(src, "en", en, groups) + build_chunks(src, "fr", fr, groups)


def load_sources(path: Path = SOURCES_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def ingest_all(raw_dir: Path = RAW_DIR, out: Path = CHUNKS_FILE) -> list[Chunk]:
    sources = load_sources()
    chunks: list[Chunk] = []
    for src in sources["documents"]:
        chunks.extend(pair_document(src, raw_dir))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")
    return chunks


def load_chunks(path: Path = CHUNKS_FILE) -> list[Chunk]:
    return [Chunk(**json.loads(l)) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


if __name__ == "__main__":  # python -m policypair.ingest
    cs = ingest_all()
    by = {}
    for c in cs:
        by.setdefault((c.doc_id, c.lang), []).append(c)
    for (d, l), v in sorted(by.items()):
        print(f"{d:10s} {l}  {len(v):4d} chunks  avg {sum(len(c.text) for c in v)//len(v)} chars")
    print(f"total {len(cs)} chunks -> {CHUNKS_FILE.relative_to(CHUNKS_FILE.parents[2])}")
