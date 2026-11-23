# PolicyPair eval — backend `cohere`, set `main`

Models: {'embed': 'embed-v4.0', 'rerank': 'rerank-v3.5', 'chat': 'command-a-03-2025'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.95 | 0.933 | 0.967 |
| hit@3 | 0.95 | 0.933 | 0.967 |
| hit@k | 0.983 | 0.967 | 1.0 |
| recall@pool | 1.0 | 1.0 | 1.0 |
| mrr | 0.958 | 0.942 | 0.973 |
| citation_hit | 0.983 | 0.967 | 1.0 |
| citation_prec | 0.672 | 0.629 | 0.714 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| correct | 0.983 | 0.967 | 1.0 |

**EN/FR agreement** over 30 pairs:

- same_top1: 0.967
- retrieval_jaccard: 0.757
- citation_jaccard: 0.666
- both_correct: 0.967
- same_behaviour: 1.0
- answer_cosine: 0.716

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| comparative | 4 | 1.0 | 1.0 | None | 0.0 |
| definition | 2 | 1.0 | 1.0 | None | 0.0 |
| factoid | 20 | 0.95 | 0.95 | None | 0.0 |
| procedural | 24 | 1.0 | 1.0 | None | 0.0 |
| scenario | 10 | 1.0 | 1.0 | None | 0.0 |

**Incorrect behaviour (1):** p16-en

**Retrieval misses (1):** p16-en
