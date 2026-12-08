import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select

from app.core.database import get_session_factory
from app.models import JobRole
from app.rag.ingestion import ingest_document
from app.rag.parsers import parse_document
from scripts.paths import data_root

REGMI_URI = "https://www.kaggle.com/datasets/kshitizregmi/jobs-and-job-description"
CLEF_COMMIT = "a9a576eb7362d76a5435de69b83bdb650bd86e90"
BENEFIT_FILES = {"Continuing Education.md", "Healthcare and Disability Insurance.md", "Holiday List.md", "New Parent Leave.md", "Other Protected Absences.md", "Referral Bonuses.md", "Sabbatical.md", "Vacation and Sick Leave.md"}


def _job_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows or not {"source_row_id", "job_title", "job_description"}.issubset(rows[0]):
        raise ValueError("Curated CSV requires source_row_id, job_title and job_description.")
    seen, result = set(), []
    for row in rows:
        row["job_description"] = row["job_description"].replace("\r\n", "\n").replace("\r", "\n")
        digest = hashlib.sha256(row["job_description"].encode()).hexdigest()
        if row.get("description_sha256") and row["description_sha256"] != digest:
            raise ValueError("The curated job checksum does not match its description.")
        if digest not in seen:
            result.append(row)
            seen.add(digest)
    return result


def _resolve_role_ids(db, titles, mapping):
    roles = db.scalars(select(JobRole).where(JobRole.is_open.is_(True))).all()
    result = {}
    for title in titles:
        matches = [role for role in roles if role.title == title and (not mapping or title not in mapping or role.id == mapping[title])]
        if len(matches) != 1:
            raise ValueError(f"Open role {title!r} resolves to {len(matches)} records; supply an exact role mapping.")
        result[title] = matches[0].id
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate or explicitly approve the licensed demo corpus.")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--created-by", help="Active manager UUID required for approval")
    parser.add_argument("--role-map", type=Path)
    parser.add_argument("--jobs", type=Path, default=data_root() / "jobs/curated_jobs.csv")
    args = parser.parse_args(argv)
    if args.approve and not args.created_by:
        parser.error("--approve requires --created-by")
    rows = _job_rows(args.jobs)
    policies = sorted((data_root() / "policies/clef").glob("*.md"))
    for path in policies:
        parse_document(path)
    for row in rows:
        parse_document(row["job_description"].encode(), filename="role.md")
    print(f"Validated {len(policies)} policy files and {len(rows)} deduplicated job rows.")
    if not args.approve:
        print("Dry-run only. No database or Chroma writes. Approval requires an active HR manager.")
        return 0
    mapping = json.loads(args.role_map.read_text()) if args.role_map else None
    with get_session_factory()() as db:
        role_ids = _resolve_role_ids(db, [row["job_title"] for row in rows], mapping)
        for path in policies:
            group = "Benefits and Perks" if path.name in BENEFIT_FILES else "Employment Policies"
            source_uri = f"https://github.com/clef/handbook/blob/{CLEF_COMMIT}/{quote(group + '/' + path.name)}"
            ingest_document(db, path, title=path.stem, doc_type="policy", source_uri=source_uri,
                            license="CC0-1.0", created_by=args.created_by, is_demo=True,
                            department=group)
        for row in rows:
            role = db.get(JobRole, role_ids[row["job_title"]])
            ingest_document(db, row["job_description"].encode(), filename="role.md", title=row["job_title"],
                            doc_type="job_description", job_id=role_ids[row["job_title"]],
                            source_uri=f"{REGMI_URI}#source-row-{row['source_row_id']}",
                            license="CC0-labelled on source page", created_by=args.created_by, is_demo=True,
                            department=role.department if role else None)
    print("Approved demo corpus indexed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
