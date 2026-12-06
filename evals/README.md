# Evaluations

Store repeatable evaluation datasets, scenarios, and scoring criteria for agent and RAG behavior here.

`golden_dataset.json` defines representative resume/JD comparisons, a PII invariance pair, and HR policy source expectations. Run `python scripts/evaluate_matching.py` for deterministic match and ranking consistency checks. Run `RUN_RAG_INTEGRATION=1 pytest tests/test_rag_integration.py -q` for the Chroma/multilingual-embedding retrieval smoke evaluation; the test reports source hit rate, MRR, and an explicitly labelled answer-groundedness proxy in its result payload. It does not establish independent HR answer accuracy.

## Team 2 evaluation suite

Run from the project root with the project dependencies installed:

- `python -m evals.eval_tools` evaluates CV parsing, PII masking and matching against `evals/golden` (11 CVs, 4 jobs, expected parses and human tier labels; the labelling rule is in `evals/golden/README.md`).
- `python -m evals.bias_eval` changes one irrelevant detail at a time (name, personal-information lines, university) and checks scores and tiers do not move.
- `python -m evals.rag_eval` runs `evals/golden/policy_questions.json` through retrieval and answers at several score thresholds (needs the full RAG dependencies; the first run downloads the embedding model).
- Reports are written to `evals/reports/` (`tools_report`, `bias_report`, `rag_report`, as `.md` and `.json`).
- `evals/golden_dataset.json` and `scripts/evaluate_matching.py` are a small separate smoke check and are unchanged.
