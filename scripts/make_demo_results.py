"""Fill the HR Screening page with REAL results: run parse_resume and match_resume_to_role
on every golden CV for every golden job, and save the output for the page.

Run from the project root:
    python scripts/make_demo_results.py

Writes ui/mock_data/screening_results.json (this replaces the hand-written sample data).
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # so `app` and `evals` are importable

from app.tools import match_resume_to_role, parse_resume  # noqa: E402
from evals.common import GOLDEN, load_jobs  # noqa: E402

OUT = ROOT / "ui" / "mock_data" / "screening_results.json"
SUPPORTED = {".txt", ".docx", ".pdf"}


def candidate_label(cv_path: Path) -> str:
    m = re.match(r"cv_(\d+)", cv_path.stem)
    return f"Candidate {int(m.group(1))}" if m else cv_path.stem


def main() -> int:
    jobs = load_jobs()
    cvs = sorted(p for p in (GOLDEN / "cvs").glob("*") if p.suffix.lower() in SUPPORTED)
    items, skipped = [], []
    for cv in cvs:
        try:
            resume = parse_resume(cv)
        except Exception as exc:
            skipped.append(f"{cv.name}: {type(exc).__name__}: {exc}")
            continue
        for jid, job in jobs.items():
            result = match_resume_to_role(resume, job)
            items.append({
                "application_id": f"app_{cv.stem}_{jid}",
                "candidate_label": candidate_label(cv),
                "job_title": job.title,
                "source_cv": cv.name,
                "result": result.model_dump(),
            })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(items)} results ({len(cvs) - len(skipped)} CVs x {len(jobs)} jobs) to {OUT}")
    for line in skipped:
        print("SKIPPED", line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
