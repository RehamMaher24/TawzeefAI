# Evaluations

Store repeatable evaluation datasets, scenarios, and scoring criteria for agent and RAG behavior here.

`golden_dataset.json` defines representative resume/JD comparisons, a PII invariance pair, and HR policy source expectations. Run `python scripts/evaluate_matching.py` for deterministic match and ranking consistency checks. Run `RUN_RAG_INTEGRATION=1 pytest tests/test_rag_integration.py -q` for the Chroma/multilingual-embedding retrieval smoke evaluation; the test reports source hit rate, MRR, and an explicitly labelled answer-groundedness proxy in its result payload. It does not establish independent HR answer accuracy.
