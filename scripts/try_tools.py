"""Try the additive parser and matcher: python scripts/try_tools.py resume.pdf [job.json]."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.match import JobDescription
from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/try_tools.py <resume-file> [job.json]")
    resume = parse_resume(sys.argv[1])
    print(resume.model_dump_json(indent=2, exclude={"masked_text"}))
    print("\n--- masked text used by matching ---")
    print(resume.masked_text)
    if len(sys.argv) > 2:
        job = JobDescription.model_validate_json(Path(sys.argv[2]).read_text(encoding="utf-8"))
        print("\n--- match result ---")
        print(match_resume_to_role(resume, job).model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
