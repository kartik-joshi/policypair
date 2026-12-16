# Evaluation

Models: `embed-v4.0`, `rerank-v3.5`, `command-a-03-2025`. Search keeps 40 candidates; the top 6
after reranking go to the model. Per-question answers are in [`eval/results/`](../eval/results).

## Method

Every question exists in English and French with the same expected sections, written as
clause numbers (`dadm:6.3.12`) or as a heading plus a phrase to find there. A test checks that
every expected section exists in the corpus.

- **Main set, 60 questions.** Direct questions using the policies' own vocabulary.
  "Correct" means the answer **cites an expected section**. Its wording is not scored.
- **Hard set, 48 questions.** 20 plain-language, 10 multi-hop, 10 unanswerable, 8 false-premise.
  "Correct" means it cites an expected section **and** contains the required key terms.
  For unanswerable questions, it means the answer declines.

The **offline baseline** uses character n-grams, keyword reranking and copied sentences. It
runs free in tests and shows what keyword matching alone can do.

## Main set

| Metric | Cohere | EN | FR | Offline |
|---|---|---|---|---|
| Expected section ranked first | **0.95** | 0.93 | 0.97 | 0.80 |
| Expected section in top 6 | **0.98** | 0.97 | 1.00 | 0.95 |
| Mean reciprocal rank | **0.96** | 0.94 | 0.97 | 0.87 |
| Answer cites an expected section | **0.98** | 0.97 | 1.00 | 0.92 |
| Share of cited sections that are expected | **0.67** | 0.63 | 0.71 | 0.40 |
| Answer is in the question's language | **1.00** | 1.00 | 1.00 | 1.00 |

Across the 30 pairs, the English and French questions retrieve the same top provision 97% of
the time. Their top-3 sources overlap by 0.76 and their cited provisions by 0.67 (Jaccard).

The one miss, `p16-en`, asks for the five scope elements. The answer is a bare list of headings,
and reranking prefers longer explanatory sections.

## Hard set

| Metric | Cohere | EN | FR | Offline |
|---|---|---|---|---|
| **Correct behaviour** | **0.92** | 1.00 | 0.83 | 0.27 |
| Expected section ranked first | 0.68 | 0.79 | 0.58 | 0.42 |
| Expected section in top 6 | 0.92 | 1.00 | 0.84 | 0.71 |
| Share of cited sections that are expected | 0.56 | 0.57 | 0.56 | 0.23 |
| Declines when unanswerable | 1.00 | 1.00 | 1.00 | 0.00 |
| Declines when it should answer | 0.00 | 0.00 | 0.00 | 0.00 |

By type: plain-language 0.85, multi-hop 0.90, false-premise 1.00, unanswerable 1.00.

### The four failures, all French

| Question | What went wrong |
|---|---|
| `h01-fr` What must we publish before launch? | Omits the algorithmic impact assessment. |
| `h07-fr` Can I paste a client's file into ChatGPT? | Says no for the wrong reason. The rule on personal information is not among the 40 candidates. |
| `h08-fr` What if an AI tool invents something? | Finds the FAQ, misses the section on quality. |
| `h12-fr` Which rules cover documenting decisions? | Misses clause 6.2.7 and answers from a related one. |

## Changes the evaluation drove

| Change | Effect |
|---|---|
| Align glossary terms by meaning, not position | Main set, top 6: 0.967 → 0.983 |
| Name every table row in citation labels | Citation precision: 0.685 → 0.699 |
| Put column names in table rows, and check the question's premise | False-premise: 0.75 → 1.00. Hard set: 0.875 → 0.917 |

The last change has a cost. Answers now cite more supporting context, so citation precision
fell: main 0.70 → 0.67, hard 0.66 → 0.56.

## Tested and turned off

**Per-section evidence cap.** Caps of 2 and 3 changed no metric, with pools of 12 to 40
results. A cap of 1 fixed `h08-fr` and broke `h07-en`.

**Question rewriting.** Command A rewrites the question into policy vocabulary in both languages
before search (`PP_QUERY_REWRITE=1`).

| | Off | On |
|---|---|---|
| Hard set, correct | 0.917 | 0.917 |
| Plain-language | 0.85 | **0.95** |
| Multi-hop | **0.90** | 0.80 |
| False-premise | **1.00** | 0.88 |
| Main set, expected section ranked first | **0.95** | 0.92 |
| Main set, EN/FR top-3 overlap | **0.76** | 0.49 |

**A score cut-off for declining.** The highest rerank score on an unanswerable question is
0.32. Six of the 38 answerable questions score at or below that, and five of those are answered
correctly. The model is better at deciding when to decline.

## Limits of these numbers

- The sets are small. On 48 questions, one answer moves the score by about two points.
- The questions and key were written for this project, and the system was tuned against them. There
  is no held-out set.
- Key terms show that a fact is present, not that the whole answer is right.
- One expected answer (`h07-en`) was widened after seeing the result, because the answer cited
  an FAQ entry that states the same rule. Without that change the hard set scores 0.896.
- French wording has not been reviewed by a native-speaking policy specialist.

## Reproduce

```bash
python -m policypair.evaluate --backend offline --set hard                     # free
PP_CALLS_PER_MIN=9 python -m policypair.evaluate --backend cohere --set hard   # trial key
```

A first Cohere run over both sets costs about $0.70 at list prices; repeats come from the local
cache. A trial key is limited to 10 calls a minute and 1,000 a month. Model output can vary
between runs, so fresh results may differ slightly.
