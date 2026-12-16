# PolicyPair

[![CI](https://github.com/kartik-joshi/policypair/actions/workflows/ci.yml/badge.svg)](https://github.com/kartik-joshi/policypair/actions/workflows/ci.yml)

**Ask a question about federal AI and privacy policy in English or French. Get a short answer
that cites the clause, with the official text in both languages.**

A retrieval-augmented generation (RAG) prototype for a Government of Canada policy analyst,
built on Cohere Embed, Rerank and Command A.

![PolicyPair answering in English, showing the paired French clause, then correcting a false premise in French](docs/img/demo.gif)

> Portfolio project and unofficial prototype. It is not used by, affiliated with or endorsed
> by any department. Always confirm against the linked source.

## Results

108 questions in matched English/French pairs. Full method, failures and rejected experiments:
[docs/EVALUATION.md](docs/EVALUATION.md).

| | Overall | EN | FR |
|---|---|---|---|
| **Main set** (60): cites an expected section | **98%** | 97% | 100% |
| **Hard set** (48): correct behaviour | **92%** | 100% | 83% |
| Declines out-of-corpus questions (10) | 10/10 | 5/5 | 5/5 |
| Corrects a false premise (8) | 8/8 | 4/4 | 4/4 |

On the hard set, "correct" means the answer cites an expected section *and* contains the key
fact, or declines when the corpus has no answer. The questions and answer key were written
for this project. No policy expert has reviewed them.

## Try it without an API key

Needs Python 3.11 or later.

```bash
git clone https://github.com/kartik-joshi/policypair && cd policypair
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m policypair.server      # http://127.0.0.1:8000
```

With no key, the app runs in **demo mode**: six example questions per language, answered with
recorded Cohere responses. To ask your own, copy `env.example` to `.env`, add a
`COHERE_API_KEY` and restart. On a Cohere trial key, also set `PP_CALLS_PER_MIN=9`.

## What makes it more than a basic RAG demo

| Analyst need | What it does |
|---|---|
| "Which section says that?" | Chunks follow the policy's own clause numbers, so citations land on *6.3.14*, not "page 4". |
| Both official languages | Every English chunk is paired with the French chunk for the same provision. Ingestion stops if the two versions don't line up. |
| Consistent answers in EN and FR | Search covers both languages, counts each provision once, then switches to the reader's language. Compare mode shows where the two answers cite different clauses. |
| Knowing when to trust it | It declines when the corpus has no answer and corrects wrong assumptions in the question. Both are tested. |
| Safe to put online | Per-address rate limit, daily spend cap, no question text in logs, key supplied only at runtime. |

The most useful lesson: one wrong answer looked like a prompt problem, but was a table-parsing
bug. That story, and two ideas that were tested and rejected, are in the
[case study](docs/CASE_STUDY.md).

## How it works

```mermaid
flowchart LR
  A[Official EN and FR pages] --> B[Split by clause,<br/>pair EN with FR]
  B --> C[(Embed v4<br/>index)]
  Q[Question<br/>EN or FR] --> D[Search both<br/>languages]
  C --> D
  D --> E[Count each provision once,<br/>switch to reader's language]
  E --> F[Rerank v3.5<br/>keep top 6]
  F --> G[Command A<br/>cited answer]
  G --> H[Clause links<br/>in EN and FR]
```

| Path | What it does |
|---|---|
| `policypair/ingest.py`, `align.py` | Clause-aware chunking, EN/FR pairing, glossary alignment |
| `policypair/pipeline.py`, `backends.py` | Retrieval and generation; cached, metered Cohere client |
| `policypair/server.py`, `guard.py`, `static/` | API, abuse and spend limits, web UI |
| `policypair/evaluate.py`, `eval/` | Evaluation harness, questions and saved results |
| `policypair/demo.py` | Recorded answers for keyless demo mode |

```bash
.venv/bin/python -m pytest                                   # no network, no key
.venv/bin/python -m policypair.evaluate --backend offline    # free keyword baseline
.venv/bin/python -m policypair.evaluate --backend cohere --set hard
```

The container build and deployment steps for Cloud Run and Azure are in [DEPLOY.md](DEPLOY.md).
It has been tested locally in Docker, not deployed.

## Limits

- **French plain-language questions are the weak spot.** All four hard-set failures are French.
- **Six documents**, copied on 2026-11-18. It does not track later amendments.
- **Extra citations.** About a third of the sections cited on the main set are not on the answer
  key. Many are related context, but they are noise for a reader.
- **Questions go to Cohere's API**, so hosting the app in Canada does not by itself keep them
  in Canada.

## Licence

Code: [MIT](LICENSE). The policy text belongs to the Government of Canada and is reproduced for
non-commercial use. See [NOTICE.md](NOTICE.md).
