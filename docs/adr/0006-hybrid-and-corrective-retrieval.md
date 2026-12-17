# ADR 0006: Hybrid search and a corrective second attempt

Status: accepted (Phase 4, 2026-12-17)

## Search: meaning and keywords, weighted

Qdrant searches the dense and the BM25 vectors, each with the permission and
current-version filter, and merges the two rankings by reciprocal rank fusion (k=2, dense
weighted twice).

| Variant (58 questions) | Recall@5 | MRR |
|---|---|---|
| Meaning only (Phase 2) | 0.96 | 0.87 |
| Keywords only | 0.88 | 0.80 |
| Fusion, equal weights | 0.98 | 0.87 |
| **Fusion, meaning x2** | **0.98** | **0.89** |

The weight was chosen on the same small set it is reported on, so the gain is a few
questions, not proof. Raw comparisons: `evals/results/`.

## No reranker

A local cross-encoder (`ms-marco-MiniLM-L-6-v2`) was tried on the top 20 chunks. Recall@5
fell to 0.94 (exact-code questions from 1.00 to 0.70) and it added about 2.4 seconds per
question on a laptop CPU. A hosted reranker would mean another key and sending document
text to another company. Rejected. Revisit with a larger corpus.

## Corrective step (LangGraph)

    search -> answer -> found: done
                     -> not found: reword -> search -> answer -> done

- **The answering model is the judge.** Classic corrective RAG grades each document with an
  extra model call. On a free plan (8,000 tokens a minute) a good first answer should cost
  one request, so `NOT_FOUND` is the signal.
- **Once only**, and not repeated if the new search finds nothing new.
- **The helper sees only the question**, never document text, so planted instructions
  cannot steer the second search. The same access filter applies.
- **Failure is soft:** if rewording or the second answer fails, the first reply stands.
- On 16 casually worded questions the right document reached the model for 13 with the
  person's words and 16 after rewording (`evals/rewrite_golden.yaml`).

## Grounding rules

Casual wording first produced an answer pieced together from a general handbook, with a
citation attached. The prompt now requires a source that states the answer. That change
alone made a planted FAQ tip win over the password standard, so the prompt also says formal
policy outranks FAQ, tip, comment and newsletter. Both cases are in the answer checks.

## Known limits

- The citation check confirms a number points to a real source, not that the source
  supports the sentence. A partial answer from a weak source does not trigger a retry.
- BM25 word weights are computed over the whole collection, including documents a user
  cannot read. This can nudge ranking, though it never returns such a document.
