# PolicyPair

**A bilingual (English/French) policy assistant for federal policy analysts**, built on
Cohere **Embed** (multilingual), **Rerank** and **Command A**. Ask about the Directive on
Automated Decision-Making and related Treasury Board instruments in either official
language. Every answer cites the exact clause it relies on (e.g. *DADM 6.3.12*) and links to
that clause in **both** the English and French versions.

> Status: **stage 1** (corpus, ingestion, retrieval and generation, eval, tests) is done, plus
> the **stage 2 UI** and a **deployable container** ([DEPLOY.md](DEPLOY.md)). The write-up is next.

## Why it's built this way

| Analyst need | Design choice |
|---|---|
| "Which section says that?" | Chunks follow the policy's own structure: TBS clause numbers (6.3.12) and heading paths are kept. Command A's grounded citations map back to those clause IDs. |
| Work in either official language | EN and FR pages are published as parallel texts. Ingestion **pairs** them clause by clause (`pair_id`), so the FR and EN versions of a provision are the same provision. |
| Same answer in EN and FR | Retrieval searches both languages, collapses hits by provision, then **swaps to the question's language** before rerank and generation. A French question can use evidence first found in English, and still cites French text. |
| Trust and auditability | Every citation must point at evidence that was supplied (the `grounded` metric). Gold labels are checked against the corpus in tests. |
| Small, predictable spend | Every Embed, Rerank and Chat call is cached on disk. Billed units are written to a ledger. `--estimate` prices a run before it happens. |

## Corpus (Open Government Licence – Canada)

6 instruments × 2 languages, listed with their URLs in [`data/sources.json`](data/sources.json):

- Directive on Automated Decision-Making · *Directive sur la prise de décisions automatisée*
- Policy on Service and Digital · *Politique sur les services et le numérique*
- Directive on Service and Digital · *Directive sur les services et le numérique*
- Policy on Privacy Protection · *Politique sur la protection de la vie privée*
- Guide on the Scope of the Directive on Automated Decision-Making
- Guide on the use of generative artificial intelligence

*Contains information licensed under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).*
The Directive on Privacy Impact Assessment was left out because it was rescinded on 2024-10-09.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m policypair.ingest                 # HTML -> data/processed/chunks.jsonl
.venv/bin/python -m pytest                            # 77 tests, no network, no key
.venv/bin/python -m policypair.ask "Who approves a Level IV automated decision system?"
.venv/bin/python -m policypair.server                 # web UI at http://127.0.0.1:8000
```

## Web UI

`python -m policypair.server` serves a small FastAPI app and a single page with no build step.

- **Ask in English or French.** The language is auto-detected, or you can force it. The
  interface itself switches between EN and FR.
- **Clause-level citations.** Each claim carries `[n]` markers. Clicking one jumps to the
  source card. Hovering a source highlights the sentences it supports.
- **Paired sources.** Every source card can show the English and French text of the same
  provision side by side, with links to both official pages.
- **Compare EN / FR.** Answers the same question in both official languages and reports
  which provisions both answers cite and which appear in only one. This makes it obvious when
  the two language versions would give an analyst different grounds.
- Labelled as an unofficial prototype, with no Government of Canada branding. Light and
  dark themes, usable at phone width. All model text is inserted with `textContent`.

API: `GET /api/health`, `GET /api/examples`, `POST /api/ask {question, lang, compare}`, and
`GET /api/usage` (hidden unless `PP_EXPOSE_USAGE=1`).

## Deployment

`docker build -t policypair .` produces a non-root container with a prebuilt embedding
index, so cold starts make no embed calls. The Cohere key is injected at runtime. Public-demo
guards: per-IP rate limit, a daily budget on billed answers, optional HTTP Basic auth, a
strict CSP and other security headers, and logs that never contain question text. See
[DEPLOY.md](DEPLOY.md) for Cloud Run (Montréal) and Azure Container Apps (Canada Central),
configuration, spend caps and data-residency notes. On a trial key, set `PP_CALLS_PER_MIN=9`. Requests are serialised
server-side, so the UI waits instead of failing.

With a Cohere key, copy `.env.example` to `.env`, set `COHERE_API_KEY`, then:

```bash
.venv/bin/python -m policypair.ask --estimate         # projected spend (about $0.50 for index + full eval)
.venv/bin/python -m policypair.evaluate --backend cohere
.venv/bin/python -m policypair.ask --usage            # actual billed usage so far
```

Without a key, everything runs on a deterministic **offline backend** (hashed n-gram
vectors, BM25-style rerank, extractive answers). This keeps tests and CI free. Its scores are
a lexical lower bound, not the product.

## Layout

```
policypair/
  ingest.py     clean -> heading-aware, clause-aware chunks -> EN/FR pairing (refuses misaligned pairs)
  align.py      EN<->FR glossary alignment (definitions are alphabetised per language)
  backends.py   CohereBackend (cached, metered) | OfflineBackend
  pipeline.py   pair-aware search -> language swap -> rerank -> Command A with grounded citations
  evaluate.py   hit@k / MRR, citation accuracy, EN/FR agreement, language fidelity
  ask.py        CLI (answer, --estimate, --usage)     fetch.py  re-download the corpus
  server.py     FastAPI app: /api/ask (+ compare), /api/health, /api/examples; serves static/
  guard.py      rate limit, daily budget, optional Basic auth, security headers
  index.py      prebuilt embedding index (data/index/embeddings.npz) for fast cold starts
  static/       index.html, app.js, app.css (bilingual UI, no build step)
eval/
  build_questions.py   30 matched EN/FR question pairs + expected sections (source of truth)
  build_hard_questions.py  24 harder pairs: paraphrase, multi-hop, unanswerable, false premise
  questions.jsonl      generated eval set (60 questions)
  results/             latest results per backend (.md + .json)
tests/          ingestion, backends (fake Cohere client), pipeline, eval, API, secret hygiene
```

## Evaluation

60 questions (30 EN + 30 FR, matched pairs) across factoid, procedural, scenario,
comparative and definition questions. The expected sources are specs that don't depend on
language: `dadm:6.3.12` (hierarchical clause match) or `genai#s09~needle` (heading anchor plus
a phrase checked on the English side of the pair).

**Results: Cohere (embed-v4.0 · rerank-v3.5 · command-a-03-2025) vs offline baseline**

| metric | Cohere overall | Cohere EN | Cohere FR | offline |
|---|---|---|---|---|
| retrieval hit@1 | **0.95** | 0.93 | 0.97 | 0.80 |
| retrieval hit@6 | **0.98** | 0.97 | 1.00 | 0.95 |
| MRR | **0.96** | 0.94 | 0.97 | 0.87 |
| citation hit (≥1 correct section cited) | **0.98** | 0.97 | 1.00 | 0.92 |
| citation precision | **0.67** | 0.63 | 0.71 | 0.40 |
| grounded citations | 1.00 | 1.00 | 1.00 | 1.00 |
| answer in the question's language | 1.00 | 1.00 | 1.00 | 1.00 |

EN/FR agreement over 30 pairs (Cohere): same top-1 provision **0.97** · both answers cite a
correct section **0.97** · top-3 retrieval overlap 0.76 · cited-provision overlap 0.67 ·
cross-lingual answer cosine 0.72.

**What the eval caught.** The first Cohere run exposed an ingestion bug. Each glossary is
alphabetised in its own language, so pairing definitions by position matched the wrong
terms (e.g. *automated decision system* with *Décision administrative*).
[`policypair/align.py`](policypair/align.py) now aligns the 80 glossary entries one-to-one
using multilingual embeddings and writes a reviewable
[`glossary_alignment.json`](data/processed/glossary_alignment.json). A test checks the
alignment against the glossaries' own parenthetical cross-terms (73/73 agree). Without an
alignment, entries are left unpaired rather than mispaired. Effect: hit@6 0.967 → 0.983,
both-correct 0.93 → 0.97, top-3 retrieval overlap 0.67 → 0.77.

Building the UI caught a second issue. Appendix table chunks were labelled with only their
first row, so the Level IV approval answer was cited as "(Ensuring human involvement)".
Labels now name every row a chunk covers. Citation precision rose from 0.685 to 0.699 (FR 0.70 → 0.73).

**Remaining misses:** p16-en (the "five key elements" answer is a bare list of headings, and
rerank prefers the longer explanatory sections). p15 (definition of an automated decision
system) is cited correctly but not ranked first.

### Hard set (`--set hard`)

The main set uses the policies' own vocabulary, so it flatters retrieval.
[`eval/build_hard_questions.py`](eval/build_hard_questions.py) adds 24 more EN/FR pairs
(48 questions):

- **paraphrase** (10): an analyst's plain language, e.g. *"Can I paste a client's case file
  into ChatGPT to get a quick summary?"*
- **multi-hop** (5): two provisions or two instruments needed
- **unanswerable** (5): out of the corpus (per diems, EU AI Act fines); the right answer is a
  refusal
- **false premise** (4): e.g. *"Since a Level IV system only needs the deputy head's
  sign-off…"*; the answer must correct it

It also scores **key terms** in each language (does the answer contain the fact, e.g.
"Treasury Board" / "Conseil du Trésor") and **abstention** (detected in EN and FR).

| Cohere, hard set | overall | EN | FR |
|---|---|---|---|
| **correct behaviour** | **0.92** | **1.00** | 0.83 |
| retrieval hit@1 / hit@6 (answerable) | 0.68 / 0.92 | 0.79 / 1.00 | 0.58 / 0.84 |
| citation hit | 0.92 | 1.00 | 0.84 |
| key terms present | 0.92 | 1.00 | 0.84 |
| refuses when unanswerable | **1.00** | 1.00 | 1.00 |
| false refusals on answerable | **0.00** | 0.00 | 0.00 |

| by type | correct |
|---|---|
| paraphrase | 0.85 |
| multi-hop | 0.90 |
| false premise | **1.00** (was 0.75) |
| unanswerable | 1.00 |

The offline baseline drops to 0.27 correct on this set, against 0.92 on the main set.

**Findings, each confirmed by reading the answers:**

1. **False premises: fixed, and the cause was the table, not only the prompt.** For "Level
   IV only needs the deputy head", the correct Appendix C row ranked #1 in both languages,
   yet neither answer corrected the premise. A premise-check instruction (EN + FR) alone did
   not fix it; the French answer then repeated the false premise as fact. The real cause:
   table rows were stored as pipe-separated cells with the header printed once per chunk, so
   the model miscounted columns. Rows now carry their column names, with short
   "Same as level I" cells resolved: `Level III: Deputy head; Level IV: Treasury Board`. With
   both changes, all 8 false-premise answers correct the premise. For example: *"L'hypothèse
   de votre question est incorrecte. L'approbation d'un système de niveau IV doit être donnée
   par le Conseil du Trésor, et non par l'administrateur général."*
2. **Cost of the premise check:** answers cite more supporting context, so citation precision
   fell (main 0.70 → 0.67, hard 0.66 → 0.56). Answers to neutral questions occasionally gain
   a needless preamble ("The assumption … is correct"). Correctness did not regress on
   either set.
3. **French paraphrases remain the weak spot** (4 of the 6 hard-set failures; FR hit@1 0.58
   against EN 0.79). Diagnosis by rank position: h07-fr's relevant section is not in the
   top 40 vector candidates at all, because "coller le dossier d'un client dans ChatGPT"
   shares no vocabulary with "renseignements personnels". h08-fr and h12-fr are reranked to
   positions 16 and 10. **Tried and rejected: a per-section evidence cap.** A sweep over
   cap ∈ {1, 2, 3} × pool ∈ {12, 20, 40} changed nothing at caps 2 and 3. Cap 1 fixed h08-fr
   but broke h07-en. It ships disabled (`section_cap = 0`).
4. **Tried and not enabled: rewriting the question before search** (`PP_QUERY_REWRITE=1`).
   Command A rewrites the question into policy vocabulary in EN and FR. All three queries are
   searched, and the reranker sees the question plus its same-language rewrite.

   | rewrite off → on | hard correct | paraphrase | multi-hop | false premise | main hit@1 | main EN/FR top-3 overlap |
   |---|---|---|---|---|---|---|
   | | 0.917 → 0.917 | 0.85 → **0.95** | 0.90 → 0.80 | 1.00 → 0.88 | 0.95 → 0.92 | 0.76 → **0.49** |

   It fixed two French paraphrases (h01-fr, h08-fr) but caused **query drift**. The h21-en
   rewrite assumed the question was about the Service and Digital instruments, so the correct
   DADM row dropped out and the model refused. One rewrite invented an instrument (a
   "Standard on Privacy and Data Protection"). EN and FR rewrites of the same question
   diverged, which roughly halved cross-language retrieval agreement. It also adds one model
   call per question. The code stays in the repo behind the flag. A better next step is
   bilingual consistency by construction, e.g. one shared rewrite reused for both languages,
   or rewriting only when the top rerank score is low.
5. **Model-side refusal works, and a score threshold would not.** All 10 unanswerable
   questions were declined, with no false refusals. A pre-generation rerank threshold set
   above the highest unanswerable score (0.32) would also have refused 6 of 38 answerable
   questions, 4 of which were answered correctly.
6. One gold label was widened after review: h07-en cited the GenAI FAQ, which states the
   same personal-information rule. This is documented inline in the question file.

**Caveats:** 108 questions in total is still small (about ±5–7 pts). Key terms are a lexical
proxy for correctness, not a judgment of the whole answer.

**Spend:** all billed usage so far is **$3.05 at list prices**. That covers one aborted run,
ten full or partial eval runs, the evidence-cap sweep, the query-rewrite experiment, the
glossary alignment and UI testing. Re-scoring from cache is free. It ran on a free trial key, so nothing was actually
charged. The trial key's 10 calls/min limit is handled with `PP_CALLS_PER_MIN=9` and retry
on HTTP 429.
