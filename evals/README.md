# Evaluations

Repeatable checks for the AI tools, measured against the golden dataset in `evals/golden/`.
Run every command from the project root, with the virtual environment active.

| Command | What it checks | Output |
|---|---|---|
| `python -m evals.eval_tools` | `parse_resume` accuracy, PII masking, `match_resume_to_role` tiers and ranking | `evals/reports/tools_report.md` and `.json` |
| `python -m evals.bias_eval` | whether names, personal details or the university move the score | `evals/reports/bias_report.md` and `.json` |
| `pytest tests/unit/test_eval_metrics.py` | the metric helpers themselves | pass / fail |

RAG evaluation of the policy chat is in `scripts/evaluate_rag.py` (Team 1) and is being extended
in `evals/` with retrieval and faithfulness metrics.

## Reading the reports

- **Tool report:** the Summary table gives the headline numbers. "Matching disagreements" lists
  every case where the matcher disagreed with the human label. These are the cases to look at first.
- **Bias report:** a change type passes when no score moved by more than 0.5 points and no
  recommendation tier changed. "Largest changes" shows the worst cases.

## Limits

- The golden dataset is small (9 CVs with ground truth, 3 jobs). It finds bugs; it does not
  measure real-world accuracy.
- The human labels follow the rubric in `evals/golden/README.md`.
- Bias checks vary only names, personal-information lines and the university.
