# PolicyPair eval — backend `cohere`

Models: {'embed': 'embed-v4.0', 'rerank': 'rerank-v3.5', 'chat': 'command-a-03-2025'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.95 | 0.933 | 0.967 |
| hit@3 | 0.95 | 0.933 | 0.967 |
| hit@k | 0.983 | 0.967 | 1.0 |
| recall@pool | 1.0 | 1.0 | 1.0 |
| mrr | 0.958 | 0.942 | 0.973 |
| citation_hit | 0.983 | 0.967 | 1.0 |
| citation_prec | 0.699 | 0.673 | 0.726 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |

**EN/FR agreement** over 30 pairs:

- same_top1: 0.933
- retrieval_jaccard: 0.773
- citation_jaccard: 0.636
- both_correct: 0.967
- answer_cosine: 0.723

**Retrieval misses (1):** p16-en
