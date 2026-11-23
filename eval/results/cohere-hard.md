# PolicyPair eval — backend `cohere`, set `hard`

Models: {'embed': 'embed-v4.0', 'rerank': 'rerank-v3.5', 'chat': 'command-a-03-2025'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.737 | 0.842 | 0.632 |
| hit@3 | 0.816 | 0.895 | 0.737 |
| hit@k | 0.921 | 1.0 | 0.842 |
| recall@pool | 0.974 | 1.0 | 0.947 |
| mrr | 0.797 | 0.888 | 0.706 |
| citation_hit | 0.895 | 1.0 | 0.789 |
| citation_prec | 0.655 | 0.735 | 0.575 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| key_terms | 0.868 | 0.947 | 0.789 |
| correct | 0.875 | 0.958 | 0.792 |
| abstain_when_unanswerable | 1.0 | 1.0 | 1.0 |
| false_abstain | 0.0 | 0.0 | 0.0 |

**EN/FR agreement** over 24 pairs:

- same_top1: 0.583
- retrieval_jaccard: 0.5
- citation_jaccard: 0.626
- both_correct: 0.792
- same_behaviour: 1.0
- answer_cosine: 0.605

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| false_premise | 8 | 0.75 | 1.0 | 0.75 | 0.0 |
| multihop | 10 | 0.9 | 0.9 | 0.9 | 0.0 |
| paraphrase | 20 | 0.85 | 0.9 | 0.9 | 0.0 |
| unanswerable | 10 | 1.0 | None | None | 1.0 |

Top rerank score — answerable: {"min": 0.0501, "median": 0.7261, "max": 0.9243} · unanswerable: {"min": 0.0161, "median": 0.13065, "max": 0.3229}

**Incorrect behaviour (6):** h01-fr, h07-fr, h08-fr, h12-fr, h21-en, h21-fr

**Retrieval misses (3):** h07-fr, h08-fr, h12-fr
