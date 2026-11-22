import argparse
import csv

from sqlalchemy import select

from app.core.database import get_session_factory
from app.models import JobRole, User
from app.services.audit import record_event
from scripts.import_corpus import main as import_corpus
from scripts.paths import data_root

KNOWN_SKILLS = ["Python", "Django", "Java", "PHP", "SQL", "PostgreSQL", "Docker", "Kubernetes", "Linux", "AWS", "REST", "Git"]


def main():
    parser = argparse.ArgumentParser(description="Create explicitly labelled demo roles and index licensed sample documents.")
    parser.add_argument("--manager-email", required=True)
    parser.add_argument("--approve-demo", action="store_true")
    args = parser.parse_args()
    if not args.approve_demo:
        parser.error("Pass --approve-demo to confirm these historical documents are demo data, not employer policy.")
    rows = list(csv.DictReader((data_root() / "jobs/curated_jobs.csv").open(encoding="utf-8")))
    with get_session_factory()() as db:
        manager = db.scalar(select(User).where(User.email == args.manager_email.strip().lower(), User.role == "hr_manager", User.is_active.is_(True)))
        if manager is None:
            parser.error("Create an active HR manager with bootstrap_admin.py first.")
        manager_id = manager.id
        for row in rows:
            existing = db.scalars(select(JobRole).where(JobRole.title == row["job_title"], JobRole.is_open.is_(True))).all()
            if len(existing) > 1:
                parser.error(f"Multiple open roles named {row['job_title']}; resolve them before seeding.")
            if existing:
                continue
            description = row["job_description"]
            role = JobRole(title=row["job_title"], description="[DEMO — historical dataset, not a live vacancy]\n" + description, required_skills=[skill for skill in KNOWN_SKILLS if skill.lower() in description.lower()], experience_years=0, department="Demo", qualifications="See source description; HR must define structured requirements before screening.")
            db.add(role)
            db.flush()
            record_event(db, manager_id, "job.demo_imported", "job", role.id, {"source_row_id": row["source_row_id"], "is_demo": True})
        db.commit()
    return import_corpus(["--approve", "--created-by", manager_id])


if __name__ == "__main__":
    raise SystemExit(main())
