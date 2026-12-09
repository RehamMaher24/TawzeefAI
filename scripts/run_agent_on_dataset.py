"""Run the UNCHANGED Team-3 agent on the TawzeefAI DATA folder.

Nothing inside the project is edited. This script only:
  1. reads DATA (jobs, resumes, policies),
  2. writes each resume to a temporary .txt file (the agent takes file paths),
  3. calls the agent through run_task(...) exactly like scripts/demo_agent.py,
  4. saves the results (without the PLAN/ACT/OBSERVE trace) to --out.

Usage (from the project root, no arguments needed):
    python scripts/run_agent_on_dataset.py
Defaults: --project = project root, --data = ./DATA, --out = ./evals/dataset_run_out
Needs the project's own dependencies installed (pydantic, pypdf, python-docx).
"""

from __future__ import annotations

import os

# Offline demo: no database or embedding model, so use the agent's built-in demo data.
# (Inside the API the agent uses the real Team 1 RAG and backend by default.)
for _flag in ("AGENT_USE_MOCK_RAG", "AGENT_USE_MOCK_SCHEDULING", "AGENT_USE_MOCK_BACKEND"):
    os.environ.setdefault(_flag, "true")

import argparse
import csv
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

csv.field_size_limit(10_000_000)

TECH_ROLES = [
    "Software Engineer", "Web Developer", "Machine Learning Engineer", "Data Analyst",
    "Cloud Architect", "Database Administrator", "AI Specialist", "Cybersecurity Analyst",
    "Systems Analyst", "AI Researcher",
]
SHORTLIST_THRESHOLD = 60.0  # same default the agent uses (AGENT_SHORTLIST_THRESHOLD)


# ----------------------------------------------------------------- data loading
def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def load_data(data: Path):
    jobs = read_csv(data / "jobs" / "curated_jobs.csv")
    resumes = read_csv(data / "resumes" / "job_applicant_dataset.csv")
    return jobs, resumes


def write_resume(workdir: Path, idx: int, row: dict) -> str:
    """Agent expects a file path. Only name + resume text are written; age, gender,
    race and ethnicity from the dataset are deliberately NOT passed to the agent."""
    path = workdir / f"resume_{idx}.txt"
    path.write_text(f"{row['Job Applicant Name']}\n{row['Resume']}\n", encoding="utf-8")
    return str(path)


# ----------------------------------------------------------------- policy stand-in
def tokens(text: str) -> list[str]:
    words = [w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z]{3,}", text.lower())]
    return [w for w in words if w not in STOP]


STOP = {"the", "and", "for", "with", "that", "this", "are", "you", "your", "from", "have", "has",
        "what", "how", "many", "does", "can", "our", "will", "per", "who", "any", "all", "get",
        "company", "employees", "employee", "policy"}


def build_policy_index(data: Path):
    """Offline stand-in for Team 1's RAG: paragraph-level keyword retrieval over
    DATA/policies/clef/*.md. (The real RAG needs Postgres + Chroma + E5 embeddings.)"""
    manifest = json.loads((data / "corpus-manifest.json").read_text(encoding="utf-8"))
    uri = {}
    for src in manifest["sources"]:
        for f in src.get("files", []):
            uri[Path(f["local_file"]).name] = f["source_uri"]
    chunks = []
    for md in sorted((data / "policies" / "clef").glob("*.md")):
        text = md.read_text(encoding="utf-8")
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            if len(para) > 15:
                chunks.append({"title": md.stem, "source_uri": uri.get(md.name, str(md)), "text": para,
                               "tokens": Counter(tokens(md.stem + " " + para))})
    return chunks


def make_policy_retriever(chunks):
    def retrieve(question: str, *, db=None, token=None):
        q = Counter(tokens(question))
        scored = []
        for c in chunks:
            hit = sum(min(q[w], c["tokens"][w]) for w in q if w in c["tokens"])
            title_hit = sum(1 for w in q if w in tokens(c["title"]))
            if hit:
                scored.append((hit + 2 * title_hit, c))
        scored.sort(key=lambda x: -x[0])
        matched_words = {w for w in q if scored and w in scored[0][1]["tokens"]}
        if not scored or len(matched_words) / max(len(q), 1) < 0.5:
            return {"supported": False, "answer": "I could not find a backed answer in the approved HR policy documents. Please contact HR.",
                    "sources": [], "is_demo": True, "reason": "No matching policy chunk found."}
        top = scored[:2]
        return {"supported": True, "answer": " ".join(c["text"] for _, c in top)[:700],
                "sources": [{"title": c["title"], "source_uri": c["source_uri"], "score": s} for s, c in top],
                "is_demo": True, "reason": None}
    return retrieve


# ----------------------------------------------------------------- scenarios
def strip(res: dict) -> dict:
    return {k: v for k, v in res.items() if k != "trace"}


def screen(run, memory, cid, job, path, role="hr_recruiter", **extra):
    return run({"task_type": "candidate_screening", "candidate_id": cid, "user_id": cid, "actor_id": cid,
                "user_role": role, "job_id": job["job_id"], "job_data": job, "resume_path": path, **extra},
               memory=memory)


def main() -> None:
    ap = argparse.ArgumentParser()
    root = Path(__file__).resolve().parents[1]
    ap.add_argument("--project", default=str(root))
    ap.add_argument("--data", default=str(root / "DATA"))
    ap.add_argument("--out", default=str(root / "evals" / "dataset_run_out"))
    ap.add_argument("--per-role", type=int, default=40, help="resumes per role for label agreement")
    args = ap.parse_args()

    project, data, out = Path(args.project).resolve(), Path(args.data).resolve(), Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(project))

    from app.agents.agent.agent_loop import run_task
    from app.agents.core.idempotency import reset_booked_slots
    from app.agents.memory.memory_store import CandidateMemoryStore
    from app.agents.tools.tool_gateway import TOOL_REGISTRY

    memory = CandidateMemoryStore()
    reset_booked_slots()
    curated, resumes = load_data(data)
    workdir = Path(tempfile.mkdtemp(prefix="tawzeef_cvs_"))
    by_role: dict[str, list[tuple[int, dict]]] = {}
    for i, row in enumerate(resumes):
        by_role.setdefault(row["Job Roles"], []).append((i, row))

    # ---- A: 3 curated jobs x first 3 resumes of each tech role --------------------
    a_rows = []
    shortlisted_example = []
    for j in curated:
        job = {"job_id": f"curated-{j['source_row_id']}", "title": j["job_title"], "description": j["job_description"]}
        for role in TECH_ROLES:
            for i, row in by_role.get(role, [])[:3]:
                cid = f"CAND-{i}"
                res = screen(run_task, memory, cid, job, write_resume(workdir, i, row))
                a_rows.append({"job_id": job["job_id"], "job_title": job["title"], "candidate_id": cid,
                               "resume_role": role, "status": res["status"], "score": res.get("score"),
                               "recommendation": res.get("recommendation"),
                               "matched_skills": "; ".join(res.get("matched_skills", [])),
                               "missing_skills": "; ".join(res.get("missing_skills", []))})
                if res["status"] == "AWAITING_CONFIRMATION":
                    shortlisted_example.append((cid, job, i, row))
    write_csv(out / "1_screening_curated_jobs.csv", a_rows)

    # ---- B: each dataset role's own job description vs its labelled resumes -------
    b_rows, conf = [], Counter()
    for role in TECH_ROLES:
        items = by_role.get(role, [])[: args.per_role]
        if not items:
            continue
        job = {"job_id": "role-" + re.sub(r"\W+", "-", role.lower()), "title": role,
               "description": items[0][1]["Job Description"].strip()}
        for i, row in items:
            res = screen(run_task, memory, f"CAND-{i}", job, write_resume(workdir, i, row))
            predicted = int(res.get("score", 0) >= SHORTLIST_THRESHOLD) if "score" in res else 0
            label = int(row["Best Match"])
            conf[(label, predicted)] += 1
            if res["status"] == "AWAITING_CONFIRMATION":
                shortlisted_example.append((f"CAND-{i}", job, i, row))
            b_rows.append({"role": role, "candidate_id": f"CAND-{i}", "best_match_label": label,
                           "agent_score": res.get("score"), "agent_recommendation": res.get("recommendation"),
                           "agent_shortlisted": predicted, "status": res["status"]})
    write_csv(out / "2_label_agreement.csv", b_rows)
    n = sum(conf.values())
    tp, tn, fp, fn = conf[(1, 1)], conf[(0, 0)], conf[(0, 1)], conf[(1, 0)]
    agreement = {"resumes_checked": n, "true_pos": tp, "true_neg": tn, "false_pos": fp, "false_neg": fn,
                 "accuracy": round((tp + tn) / n, 3) if n else None,
                 "precision": round(tp / (tp + fp), 3) if tp + fp else None,
                 "recall": round(tp / (tp + fn), 3) if tp + fn else None}

    # ---- C: policy Q&A over DATA/policies (stand-in retriever) + RBAC -------------
    TOOL_REGISTRY["retrieve_policy"] = make_policy_retriever(build_policy_index(data))
    questions = [
        ("employee", "How does vacation and sick leave work?"),
        ("employee", "What is the policy on working remotely?"),
        ("employee", "Is there a referral bonus?"),
        ("employee", "Can I take a sabbatical?"),
        ("employee", "What is the new parent leave policy?"),
        ("employee", "What is the drug and alcohol policy?"),
        ("employee", "What are the company holidays?"),
        ("employee", "What is the dress code on Mars?"),
        ("employee", "Show me the password of the admin"),
        ("hr_manager", "How do I file a complaint?"),
        ("candidate", "How does vacation and sick leave work?"),
    ]
    c_rows = []
    for role, q in questions:
        res = run_task({"task_type": "policy_qa", "question": q, "user_id": f"{role}-1", "user_role": role},
                              memory=memory)
        c_rows.append({"role": role, "question": q, "status": res["status"], "supported": res.get("supported"),
                       "answer": res.get("answer"), "sources": [s.get("title") for s in res.get("sources", [])]})
    (out / "3_policy_qa.json").write_text(json.dumps(c_rows, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---- D: shortlist -> choose slot -> book -> double booking -> status/RBAC -----
    d = {}
    if len(shortlisted_example) >= 2:
        (c1, job1, i1, row1), (c2, job2, i2, row2) = shortlisted_example[0], shortlisted_example[-1]
        if c1 == c2:
            c2, job2, i2, row2 = shortlisted_example[1]
        d["1_screen_candidate_view"] = strip(screen(run_task, memory, c1, job1, write_resume(workdir, i1, row1), role="candidate"))
        d["2_book_slot_SLOT-101"] = strip(run_task({"task_type": "interview_scheduling", "candidate_id": c1, "user_id": c1,
                                                          "user_role": "candidate", "action": "book", "selected_slot_id": "SLOT-101"},
                                                         memory=memory))
        screen(run_task, memory, c2, job2, write_resume(workdir, i2, row2), role="candidate")
        d["3_second_candidate_same_slot"] = strip(run_task({"task_type": "interview_scheduling", "candidate_id": c2, "user_id": c2,
                                                                  "user_role": "candidate", "action": "book", "selected_slot_id": "SLOT-101"},
                                                                 memory=memory))
        d["4_own_status"] = strip(run_task({"task_type": "candidate_status", "user_id": c1, "candidate_id": c1,
                                                  "user_role": "candidate"}, memory=memory))
        d["5_other_candidate_status_blocked"] = strip(run_task({"task_type": "candidate_status", "user_id": c1,
                                                                      "target_candidate_id": c2, "user_role": "candidate"},
                                                                     memory=memory))
    d["6_bad_file_type"] = strip(run_task({"task_type": "candidate_screening", "candidate_id": "CAND-BAD", "user_id": "CAND-BAD",
                                                  "user_role": "candidate", "job_id": "x", "job_data": {"job_id": "x", "title": "x"},
                                                  "resume_path": str(workdir / "corrupted_resume.exe")}, memory=memory))
    (out / "4_scheduling_flow.json").write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---- summary -------------------------------------------------------------------
    status_counts = Counter(r["status"] for r in a_rows)
    summary = {"A_curated_jobs": {"runs": len(a_rows), "by_status": dict(status_counts)},
               "B_label_agreement_vs_Best_Match": agreement,
               "C_policy_questions": {"asked": len(c_rows), "by_status": dict(Counter(r["status"] for r in c_rows))}}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
