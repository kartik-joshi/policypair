# PolicyPair eval — backend `cohere`, set `hard`

Models: {'embed': 'embed-v4.0', 'rerank': 'rerank-v3.5', 'chat': 'command-a-03-2025'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.684 | 0.789 | 0.579 |
| hit@3 | 0.868 | 0.895 | 0.842 |
| hit@k | 0.921 | 0.947 | 0.895 |
| recall@pool | 0.974 | 1.0 | 0.947 |
| mrr | 0.774 | 0.846 | 0.702 |
| citation_hit | 0.921 | 0.947 | 0.895 |
| citation_prec | 0.558 | 0.575 | 0.54 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| key_terms | 0.895 | 0.947 | 0.842 |
| correct | 0.917 | 0.958 | 0.875 |
| abstain_when_unanswerable | 1.0 | 1.0 | 1.0 |
| false_abstain | 0.026 | 0.053 | 0.0 |

**EN/FR agreement** over 24 pairs:

- same_top1: 0.458
- retrieval_jaccard: 0.4
- citation_jaccard: 0.489
- both_correct: 0.833
- same_behaviour: 0.958
- answer_cosine: 0.669

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| false_premise | 8 | 0.875 | 0.875 | 0.875 | 0.125 |
| multihop | 10 | 0.8 | 0.9 | 0.8 | 0.0 |
| paraphrase | 20 | 0.95 | 0.95 | 0.95 | 0.0 |
| unanswerable | 10 | 1.0 | None | None | 1.0 |

Top rerank score — answerable: {"min": 0.0859, "median": 0.7098, "max": 0.9243} · unanswerable: {"min": 0.029, "median": 0.23975, "max": 0.5363}

**Incorrect behaviour (4):** h07-fr, h11-fr, h12-fr, h21-en

**Retrieval misses (3):** h07-fr, h12-fr, h21-en
