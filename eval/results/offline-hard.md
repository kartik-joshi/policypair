# PolicyPair eval — backend `offline`, set `hard`

Models: {'embed': 'hashed char-4gram', 'rerank': 'bm25-lite', 'chat': 'extractive'}  ·  evidence k=6  ·  candidate pool=40

| metric | overall | EN | FR |
|---|---|---|---|
| hit@1 | 0.421 | 0.316 | 0.526 |
| hit@3 | 0.632 | 0.632 | 0.632 |
| hit@k | 0.711 | 0.789 | 0.632 |
| recall@pool | 0.895 | 0.947 | 0.842 |
| mrr | 0.529 | 0.489 | 0.57 |
| citation_hit | 0.632 | 0.632 | 0.632 |
| citation_prec | 0.228 | 0.228 | 0.228 |
| grounded | 1.0 | 1.0 | 1.0 |
| lang_ok | 1.0 | 1.0 | 1.0 |
| key_terms | 0.342 | 0.368 | 0.316 |
| correct | 0.271 | 0.292 | 0.25 |
| abstain_when_unanswerable | 0.0 | 0.0 | 0.0 |
| false_abstain | 0.0 | 0.0 | 0.0 |

**EN/FR agreement** over 24 pairs:

- same_top1: 0.417
- retrieval_jaccard: 0.242
- citation_jaccard: 0.242
- both_correct: 0.25
- same_behaviour: 1.0
- answer_cosine: n/a

| type | n | correct | hit@k | key terms | abstained |
|---|---|---|---|---|---|
| false_premise | 8 | 0.75 | 1.0 | 0.75 | 0.0 |
| multihop | 10 | 0.2 | 0.8 | 0.2 | 0.0 |
| paraphrase | 20 | 0.25 | 0.55 | 0.25 | 0.0 |
| unanswerable | 10 | 0.0 | None | None | 0.0 |

Top rerank score — answerable: {"min": 1.0, "median": 1.0, "max": 1.0} · unanswerable: {"min": 1.0, "median": 1.0, "max": 1.0}

**Incorrect behaviour (35):** h01-en, h01-fr, h02-en, h02-fr, h03-en, h03-fr, h04-en, h04-fr, h05-en, h05-fr, h06-en, h06-fr, h07-en, h07-fr, h08-fr, h11-en, h11-fr, h12-en, h12-fr, h13-en, h13-fr, h15-en, h15-fr, h16-en, h16-fr, h17-en, h17-fr, h18-en, h18-fr, h19-en, h19-fr, h20-en, h20-fr, h21-en, h21-fr

**Retrieval misses (11):** h01-fr, h02-en, h02-fr, h03-en, h03-fr, h05-en, h06-en, h06-fr, h08-fr, h12-fr, h13-fr
