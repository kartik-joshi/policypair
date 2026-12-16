# Case study: a bilingual policy assistant you can check

## The problem

A federal policy analyst gets a question such as "Who signs off on a Level IV automated
decision system?" The answer is one cell in a table in an appendix. They need the exact
clause, and it has to hold in both English and French, because both versions are official.

A fluent answer without a source is no use to them. So the project set three requirements: cite the
clause, behave the same in both languages, and say so when the documents have no answer.

## The approach

The corpus is six Treasury Board instruments and guides on AI, digital service and privacy, in both
languages. Each document is split along its own clause numbers, and each English chunk is
paired with the French chunk for the same provision.

A question searches both languages at once. Each provision counts once, is switched to the
reader's language, then reranked. Command A answers from the top six and cites them.

The first 60 test questions were written before any tuning. When those turned out too easy, 48
harder ones followed: plain-language wording, questions needing two clauses, questions with no answer in the corpus,
and questions built on a false assumption.

## Three bugs the evaluation found

### The prompt problem that was a table problem

One test question was: "Since a Level IV system only needs the deputy head's sign-off, what else does the
team have to do?" The premise is wrong. Level IV needs Treasury Board approval.

The right table row ranked first, yet the model accepted the premise. Telling the
prompt to check assumptions made the French answer worse: it repeated the mistake as fact.

The cause was upstream. Table rows were stored like this, with the header far above:

```
Approval ... | Assistant deputy minister | Same as level I | Deputy head | Treasury Board
```

The model had to count cells to know which level each belonged to, and it miscounted. The
fix was to write the column names into each row:

```
Approval ... — Level I: Assistant deputy minister; ... Level III: Deputy head; Level IV: Treasury Board
```

With both changes, all eight false-premise answers corrected the premise.

![The French answer opens by rejecting the false premise and cites the Treasury Board row](img/false-premise-fr.png)

### The glossary that was paired wrong

English and French pages share clause numbers, so pairing by position worked, except in the
glossaries. Each is alphabetical in its own language, so "automated decision system" was
paired with "En production".

The 80 terms are now matched by meaning with multilingual embeddings, and the result is saved in
a file a person can review. Two of the glossaries print the other language's term in brackets, which
gives an independent check: 73 of 73 agree.

### The citation that pointed at the wrong row

An answer about approval was correct, but its citation label read "Ensuring human
involvement", because the label named only the first of two rows in that chunk. An analyst
following it would have doubted a right answer. Labels now name every row they cover.

## Two ideas tested and rejected

**Limiting how many chunks one section can supply.** FAQ chunks seemed to be crowding out
better evidence. Limits of two and three changed nothing. A limit of one fixed one French
question and broke an English one. It ships turned off.

**Rewriting questions into policy language.** This raised plain-language questions from 85% to
95%. But it lowered false-premise questions from 100% to 88%, and the overlap between English
and French sources fell from 0.76 to 0.49. One rewrite cited a standard that is not in the
corpus. Consistency across languages was a core requirement, so it stays off.

## Where it stands

It cites an expected section for 98% of the direct questions and behaves correctly on 92% of
the hard ones: 100% in English, 83% in French. All the API usage to build and evaluate it came
to about $3 at list prices.

The French gap is the main open problem. "Can I paste a client's file into ChatGPT?" shares no
words with a rule about "renseignements personnels", and search does not bridge that.

## Next steps with a real client

1. Have bilingual policy staff write questions and review answers. The in-house answer key is the
   biggest weakness in these numbers.
2. Collect the questions analysts really ask, especially in French, and fix retrieval on those.
3. Cover the full policy suite and detect amendments, since an outdated clause is a wrong answer.
4. Settle where prompts are processed and put the app behind the department's sign-in.
