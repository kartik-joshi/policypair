# PolicyPair eval — backend `offline`, set `main`

Models: {'embed': 'hashed char-4gram', 'rerank': 'bm25-lite', 'chat': 'extractive'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.8 | 0.867 | 0.733 |
| hit@3 | 0.917 | 0.967 | 0.867 |
| hit@k | 0.95 | 0.967 | 0.933 |
| recall@pool | 0.983 | 1.0 | 0.967 |
| mrr | 0.867 | 0.917 | 0.817 |
| citation_hit | 0.917 | 0.967 | 0.867 |
| citation_prec | 0.4 | 0.422 | 0.378 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| correct | 0.917 | 0.967 | 0.867 |

**EN/FR agreement** over 30 pairs:

- same_top1: 0.7
- retrieval_jaccard: 0.403
- citation_jaccard: 0.403
- both_correct: 0.867
- same_behaviour: 1.0
- answer_cosine: n/a

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| comparative | 4 | 1.0 | 1.0 | None | 0.0 |
| definition | 2 | 0.0 | 0.5 | None | 0.0 |
| factoid | 20 | 0.9 | 0.95 | None | 0.0 |
| procedural | 24 | 0.958 | 0.958 | None | 0.0 |
| scenario | 10 | 1.0 | 1.0 | None | 0.0 |

**Incorrect behaviour (5):** p09-fr, p12-fr, p15-en, p15-fr, p16-fr

**Retrieval misses (3):** p09-fr, p12-fr, p15-en
