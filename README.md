# PolicyPair

**A bilingual (English/French) policy assistant for federal policy analysts**, built on
Cohere **Embed** (multilingual), **Rerank** and **Command A**. Ask about the Directive on
Automated Decision-Making and related Treasury Board instruments in either official
language. Every answer cites the exact clause it relies on (e.g. *DADM 6.3.12*) and links to
that clause in **both** the English and French versions.

> Status: **stage 1**: corpus, ingestion, retrieval and generation, eval harness and tests.
> UI, deployment and write-up are stage 2.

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
.venv/bin/python -m pytest                            # 34 tests, no network, no key
.venv/bin/python -m policypair.ask "Who approves a Level IV automated decision system?"
```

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
  backends.py   CohereBackend (cached, metered) | OfflineBackend
  pipeline.py   pair-aware search -> language swap -> rerank -> Command A with grounded citations
  evaluate.py   hit@k / MRR, citation accuracy, EN/FR agreement, language fidelity
  ask.py        CLI (answer, --estimate, --usage)     fetch.py  re-download the corpus
eval/
  build_questions.py   30 matched EN/FR question pairs + expected sections (source of truth)
  questions.jsonl      generated eval set (60 questions)
  results/             latest results per backend (.md + .json)
tests/          ingestion, backends (fake Cohere client), pipeline, eval, secret hygiene
```

## Evaluation

60 questions (30 EN + 30 FR, matched pairs) across factoid, procedural, scenario,
comparative and definition questions. The expected sources are specs that don't depend on
language: `dadm:6.3.12` (hierarchical clause match) or `genai#s09~needle` (heading anchor plus
a phrase checked on the English side of the pair).

**First numbers: offline backend (no API calls)**

| metric | overall | EN | FR |
|---|---|---|---|
| retrieval hit@1 | 0.82 | 0.87 | 0.77 |
| retrieval hit@6 | 0.95 | 0.97 | 0.93 |
| MRR | 0.88 | 0.92 | 0.84 |
| citation hit (≥1 correct section cited) | 0.93 | 0.97 | 0.90 |
| citation precision | 0.40 | 0.42 | 0.38 |
| grounded citations | 1.00 | 1.00 | 1.00 |
| EN/FR: same top-1 provision | 0.73 | | |
| EN/FR: both answers cite a correct section | 0.90 | | |

Caveats: the questions use the policies' own vocabulary, which favours a lexical baseline.
Citation precision is low by construction, because the extractive generator cites 3
passages. The Cohere run (pending an API key) is the number that matters. It adds
cross-lingual answer cosine, which the offline backend can't measure.
