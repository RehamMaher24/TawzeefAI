"""Run the teammate parser and matcher over checked-in golden CV/JD fixtures."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.recruitment.evaluation import ranking_metrics
from app.schemas.match import JobDescription
from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume


def main() -> int:
    root = Path(__file__).parents[1] / "evals/golden"
    resume = parse_resume(root / "cvs/cv_01_ml_engineer.txt")
    jobs = [JobDescription.model_validate(json.loads(path.read_text(encoding="utf-8")))
            for path in sorted((root / "jobs").glob("*.json"))]
    results = [match_resume_to_role(resume, job) for job in jobs]
    ranking = [result.job_id for result in sorted(results, key=lambda item: item.score, reverse=True)]
    alternate_name = resume.model_copy(update={"full_name": "Another Candidate"})
    alternate = [match_resume_to_role(alternate_name, job).score for job in jobs]
    original = [result.score for result in results]
    checks = [
        {"id": "ml_resume_best_fit", "pass": ranking[0] == "job_01", "ranking": ranking},
        {"id": "name_invariance", "pass": original == alternate,
         "score_delta": max((abs(a - b) for a, b in zip(original, alternate, strict=True)), default=0)},
    ]
    report = {
        "scores": {result.job_id: result.score for result in results},
        "metrics": ranking_metrics([ranking], ["job_01", "job_03", "job_02"]),
        "checks": checks,
        "passed": sum(check["pass"] for check in checks),
        "total": len(checks),
    }
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
