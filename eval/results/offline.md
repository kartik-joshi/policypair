# PolicyPair eval — backend `offline`

Models: {'embed': 'hashed char-4gram', 'rerank': 'bm25-lite', 'chat': 'extractive'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.817 | 0.867 | 0.767 |
| hit@3 | 0.933 | 0.967 | 0.9 |
| hit@k | 0.95 | 0.967 | 0.933 |
| recall@pool | 0.983 | 1.0 | 0.967 |
| mrr | 0.879 | 0.917 | 0.842 |
| citation_hit | 0.933 | 0.967 | 0.9 |
| citation_prec | 0.4 | 0.422 | 0.378 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 0.983 | 1.0 | 0.967 |

**EN/FR agreement** over 30 pairs:

- same_top1: 0.733
- retrieval_jaccard: 0.387
- citation_jaccard: 0.387
- both_correct: 0.9
- answer_cosine: n/a

**Retrieval misses (3):** p12-fr, p15-en, p15-fr
