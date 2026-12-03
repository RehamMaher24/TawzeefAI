"""Try the tools by hand:  python scripts/try_tools.py path/to/cv.pdf [path/to/job.json]"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` is importable

from app.schemas import JobDescription
from app.tools import match_resume_to_role, parse_resume

if len(sys.argv) < 2:
    sys.exit("usage: python scripts/try_tools.py <cv file> [job.json]")

resume = parse_resume(sys.argv[1])
print(resume.model_dump_json(indent=2, exclude={"masked_text"}))
print("\n--- masked text (this is all the LLM / matcher sees) ---")
print(resume.masked_text)

if len(sys.argv) > 2:
    with open(sys.argv[2], encoding="utf-8") as f:
        job = JobDescription(**json.load(f))
    print("\n--- match result ---")
    print(match_resume_to_role(resume, job).model_dump_json(indent=2))
