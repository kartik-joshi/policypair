# PolicyPair eval — backend `cohere`, set `hard`

Models: {'embed': 'embed-v4.0', 'rerank': 'rerank-v3.5', 'chat': 'command-a-03-2025'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.684 | 0.789 | 0.579 |
| hit@3 | 0.842 | 0.895 | 0.789 |
| hit@k | 0.921 | 1.0 | 0.842 |
| recall@pool | 0.974 | 1.0 | 0.947 |
| mrr | 0.764 | 0.853 | 0.675 |
| citation_hit | 0.921 | 1.0 | 0.842 |
| citation_prec | 0.564 | 0.57 | 0.558 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| key_terms | 0.921 | 1.0 | 0.842 |
| correct | 0.917 | 1.0 | 0.833 |
| abstain_when_unanswerable | 1.0 | 1.0 | 1.0 |
| false_abstain | 0.0 | 0.0 | 0.0 |

**EN/FR agreement** over 24 pairs:

- same_top1: 0.625
- retrieval_jaccard: 0.521
- citation_jaccard: 0.567
- both_correct: 0.833
- same_behaviour: 0.958
- answer_cosine: 0.678

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| false_premise | 8 | 1.0 | 1.0 | 1.0 | 0.0 |
| multihop | 10 | 0.9 | 0.9 | 0.9 | 0.0 |
| paraphrase | 20 | 0.85 | 0.9 | 0.9 | 0.05 |
| unanswerable | 10 | 1.0 | None | None | 1.0 |

Top rerank score — answerable: {"min": 0.0501, "median": 0.73825, "max": 0.9243} · unanswerable: {"min": 0.0161, "median": 0.13065, "max": 0.3229}

**Incorrect behaviour (4):** h01-fr, h07-fr, h08-fr, h12-fr

**Retrieval misses (3):** h07-fr, h08-fr, h12-fr
