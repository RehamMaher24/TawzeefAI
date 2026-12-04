# RAG evaluation: employee policy chat

Embedding model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 16 policy documents, top 4 results, answer mode `extractive`. Questions: `evals/golden/policy_questions.json`.

## Effect of the score threshold

| Threshold | Answer pass | Source hit | Top-1 | MRR | Evidence precision | False refusals | Correct refusals | Faithful answers |
|---|---|---|---|---|---|---|---|---|
| 0.35 | 12/12 | 12/12 | 12/12 | 1.0 | 0.854 | 0 | 2/4 | 12/12 |
| 0.45 | 12/12 | 12/12 | 12/12 | 1.0 | 0.854 | 0 | 3/4 | 12/12 |
| 0.55 | 12/12 | 12/12 | 12/12 | 1.0 | 0.896 | 0 | 4/4 | 12/12 |
| 0.65 | 9/12 | 9/12 | 9/12 | 0.75 | 1.0 | 3 | 4/4 | 9/9 |
| 0.75 | 4/12 | 4/12 | 4/12 | 0.333 | 1.0 | 8 | 4/4 | 4/4 |

A higher threshold refuses more: fewer wrong answers to out-of-scope questions, but more refusals of answerable ones. The project default is 0.55.

## Questions that failed at threshold 0.55

None. Every question behaved as expected.

## Reading the faithfulness column

In extractive mode the answer is the retrieved text itself, so faithful answers are expected by construction. The check still catches a regression in the answer code (extra or altered text). It becomes a real test only in LLM mode, which this run does not cover.

## Limits

- Questions were written against the 16 demo policy files, so results describe this corpus, not a real company's policies.
- Pass means the right policy returned and the expected phrase is in it; it does not judge completeness for a human.
- Scores depend on the embedding model; a different model needs a new threshold sweep.

Generated 2026-12-04 13:17.