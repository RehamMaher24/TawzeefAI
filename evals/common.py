"""Shared helpers for the evaluation scripts. Run them from the project root, e.g.
    python -m evals.eval_tools
"""

import json
from datetime import datetime
from pathlib import Path

from app.schemas.match import JobDescription

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "evals" / "golden"
REPORTS = ROOT / "evals" / "reports"


def load_json(name: str):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def load_jobs() -> dict[str, JobDescription]:
    jobs: dict[str, JobDescription] = {}
    for path in sorted((GOLDEN / "jobs").glob("*.json")):
        job = JobDescription(**json.loads(path.read_text(encoding="utf-8")))
        if job.job_id in jobs:
            raise ValueError(
                f"Duplicate job_id {job.job_id!r} (seen again in {path.name}). "
                "Fix the job_id inside that file so every job has its own id."
            )
        jobs[job.job_id] = job
    return jobs


def write_report(stem: str, data: dict, markdown: str) -> tuple[Path, Path]:
    REPORTS.mkdir(parents=True, exist_ok=True)
    json_path = REPORTS / f"{stem}.json"
    md_path = REPORTS / f"{stem}.md"
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    md_path.write_text(markdown.rstrip() + f"\n\n_Generated {stamp}._\n", encoding="utf-8")
    return json_path, md_path


def md_table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)
