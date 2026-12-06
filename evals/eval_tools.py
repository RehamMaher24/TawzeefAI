"""Evaluate parse_resume and match_resume_to_role against the golden dataset.

Run from the project root:
    python -m evals.eval_tools

What it checks
  PARSING   name / email / phone, skills (precision, recall, F1), years of experience,
            companies and titles, education level, and PII leaks in masked_text.
  MATCHING  recommendation tier vs the human label, missing required skills, and whether
            higher-tier candidates score above lower-tier ones for each job.

Only CVs that have an entry in evals/golden/expected_parse.json are evaluated.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume
from app.tools.vocab import degree_level
from evals.common import GOLDEN, load_json, load_jobs, md_table, write_report
from evals.metrics import digits, pairwise_tier_accuracy, prf, years_from_periods

YEARS_TOLERANCE = 0.5  # years; parsers count months slightly differently
LEVELS = {"diploma": 1, "bachelor": 2, "master": 3, "phd": 4}


def _norm(s: str | None) -> str:
    return (s or "").strip().casefold()


def pii_leaks(truth: dict, masked_text: str) -> list[str]:
    leaks = []
    text = masked_text.casefold()
    compact = re.sub(r"\s+", "", masked_text)
    for part in truth["full_name"].split():
        if len(part) > 2 and re.search(rf"\b{re.escape(part.casefold())}\b", text):
            leaks.append(f"name part '{part}'")
    if truth["email"].casefold() in text:
        leaks.append("email")
    if digits(truth["phone"]) in digits(compact):
        leaks.append("phone")
    return leaks


def evaluate_parse(truth: dict, resume) -> dict:
    res = {}
    res["name_ok"] = _norm(resume.full_name) == _norm(truth["full_name"])
    res["email_ok"] = _norm(resume.email) == _norm(truth["email"])
    res["phone_ok"] = digits(resume.phone) == digits(truth["phone"])
    res["skills"] = prf(truth["skills"], resume.skills)

    expected_years = years_from_periods(truth["experience"])
    res["years_expected"] = expected_years
    res["years_parsed"] = resume.total_experience_years
    res["years_ok"] = abs(resume.total_experience_years - expected_years) <= YEARS_TOLERANCE
    res["experience_count_ok"] = len(resume.experience) == len(truth["experience"])

    companies = [_norm(e.company) for e in resume.experience]
    titles = [_norm(e.title) for e in resume.experience]
    res["companies_found"] = sum(any(_norm(x["company"]) in c for c in companies) for x in truth["experience"])
    res["titles_found"] = sum(any(_norm(x["title"]) in t for t in titles) for x in truth["experience"])
    res["experience_total"] = len(truth["experience"])

    parsed_level = max((degree_level(e.degree) for e in resume.education), default=0)
    expected_level = max(LEVELS[e["degree_level"]] for e in truth["education"])
    res["education_level_ok"] = parsed_level == expected_level
    institutions = " ".join(_norm(e.institution) for e in resume.education)
    res["institution_ok"] = all(_norm(e["institution"]) in institutions for e in truth["education"])

    res["pii_leaks"] = pii_leaks(truth, resume.masked_text)
    return res


def run() -> dict:
    truth_all = load_json("expected_parse.json")
    expected_match = load_json("expected_match.json")
    jobs = load_jobs()

    parsed, parse_rows, errors = {}, {}, {}
    for cv, truth in truth_all.items():
        path = GOLDEN / "cvs" / cv
        if not path.exists():
            errors[cv] = "CV file not found"
            continue
        try:
            parsed[cv] = parse_resume(path)
            parse_rows[cv] = evaluate_parse(truth, parsed[cv])
        except Exception as exc:  # a crash on a golden CV is itself a finding
            errors[cv] = f"{type(exc).__name__}: {exc}"

    # ---- matching ----
    match_rows, by_job = [], defaultdict(list)
    for item in expected_match:
        cv, jid = item["cv"], item["job_id"]
        if cv not in parsed or jid not in jobs:
            continue
        result = match_resume_to_role(parsed[cv], jobs[jid])
        ok_tier = result.recommendation == item["tier"]
        ok_missing = set(result.missing_skills) == set(item["missing_required"])
        match_rows.append({
            "cv": cv, "job_id": jid, "expected_tier": item["tier"], "got_tier": result.recommendation,
            "score": result.score, "tier_ok": ok_tier, "missing_ok": ok_missing,
            "expected_missing": item["missing_required"], "got_missing": result.missing_skills,
        })
        by_job[jid].append((item["tier"], result.score))

    ranking = {}
    for jid, items in by_job.items():
        correct, total = pairwise_tier_accuracy(items)
        ranking[jid] = {"correct_pairs": correct, "total_pairs": total}

    n = len(parse_rows)
    summary = {
        "cvs_evaluated": n,
        "cvs_failed_to_parse": len(errors),
        "name_ok": sum(r["name_ok"] for r in parse_rows.values()),
        "email_ok": sum(r["email_ok"] for r in parse_rows.values()),
        "phone_ok": sum(r["phone_ok"] for r in parse_rows.values()),
        "years_ok": sum(r["years_ok"] for r in parse_rows.values()),
        "education_level_ok": sum(r["education_level_ok"] for r in parse_rows.values()),
        "cvs_with_pii_leak": sum(bool(r["pii_leaks"]) for r in parse_rows.values()),
        "mean_skill_precision": round(sum(r["skills"]["precision"] for r in parse_rows.values()) / n, 3) if n else None,
        "mean_skill_recall": round(sum(r["skills"]["recall"] for r in parse_rows.values()) / n, 3) if n else None,
        "mean_skill_f1": round(sum(r["skills"]["f1"] for r in parse_rows.values()) / n, 3) if n else None,
        "match_pairs": len(match_rows),
        "tier_correct": sum(r["tier_ok"] for r in match_rows),
        "missing_skills_correct": sum(r["missing_ok"] for r in match_rows),
        "ranking_pairs_correct": sum(v["correct_pairs"] for v in ranking.values()),
        "ranking_pairs_total": sum(v["total_pairs"] for v in ranking.values()),
    }
    return {"summary": summary, "parse": parse_rows, "parse_errors": errors, "match": match_rows, "ranking": ranking}


def to_markdown(r: dict) -> str:
    s = r["summary"]
    n, m = s["cvs_evaluated"], s["match_pairs"]
    out = ["# Tool evaluation: parse_resume and match_resume_to_role", ""]
    out += [
        "Measured against the hand-written answers in `evals/golden/`.",
        f"{n} CVs parsed, {s['cvs_failed_to_parse']} failed to parse, {m} CV-job pairs matched.", "",
        "## Summary", "",
        md_table(["Check", "Result"], [
            ["Name correct", f"{s['name_ok']}/{n}"],
            ["Email correct", f"{s['email_ok']}/{n}"],
            ["Phone correct", f"{s['phone_ok']}/{n}"],
            ["Years of experience within \u00b10.5", f"{s['years_ok']}/{n}"],
            ["Education level correct", f"{s['education_level_ok']}/{n}"],
            ["Skills: mean precision / recall / F1", f"{s['mean_skill_precision']} / {s['mean_skill_recall']} / {s['mean_skill_f1']}"],
            ["CVs where PII leaks into masked_text", f"{s['cvs_with_pii_leak']}/{n}"],
            ["Match tier agrees with the human label", f"{s['tier_correct']}/{m}"],
            ["Missing required skills correct", f"{s['missing_skills_correct']}/{m}"],
            ["Ranking: higher tier scores above lower tier", f"{s['ranking_pairs_correct']}/{s['ranking_pairs_total']} pairs"],
        ]), "",
    ]
    if r["parse_errors"]:
        out += ["## CVs that could not be parsed", ""]
        out += [f"- `{cv}`: {err}" for cv, err in r["parse_errors"].items()] + [""]

    out += ["## Parsing details", ""]
    rows = []
    for cv, p in r["parse"].items():
        rows.append([cv, f"{p['skills']['f1']}", ", ".join(p["skills"]["missing"]) or "-", ", ".join(p["skills"]["extra"]) or "-",
                     f"{p['years_parsed']} (exp {p['years_expected']})", "yes" if p["education_level_ok"] else "NO",
                     ", ".join(p["pii_leaks"]) or "-"])
    out += [md_table(["CV", "Skill F1", "Missed skills", "Extra skills", "Years", "Edu level ok", "PII leak"], rows), ""]

    bad = [x for x in r["match"] if not (x["tier_ok"] and x["missing_ok"])]
    out += ["## Matching disagreements", ""]
    if bad:
        out += [md_table(["CV", "Job", "Expected", "Got", "Score", "Missing (expected -> got)"],
                         [[x["cv"], x["job_id"], x["expected_tier"], x["got_tier"], x["score"],
                           f"{x['expected_missing']} -> {x['got_missing']}"] for x in bad]), ""]
    else:
        out += ["None. Every tier and missing-skill list matches the human labels.", ""]

    out += ["## Scores by job", ""]
    by_job = defaultdict(list)
    for x in r["match"]:
        by_job[x["job_id"]].append(x)
    for jid, rows_ in sorted(by_job.items()):
        rk = r["ranking"].get(jid, {})
        out += [f"**{jid}** (ranking pairs correct: {rk.get('correct_pairs')}/{rk.get('total_pairs')})", ""]
        out += [md_table(["CV", "Expected", "Got", "Score"],
                         [[x["cv"], x["expected_tier"], x["got_tier"], x["score"]] for x in sorted(rows_, key=lambda y: -y["score"])]), ""]
    return "\n".join(out)


def main() -> int:
    result = run()
    json_path, md_path = write_report("tools_report", result, to_markdown(result))
    s = result["summary"]
    n, m = s["cvs_evaluated"], s["match_pairs"]
    print(f"Parsed {n} CVs ({s['cvs_failed_to_parse']} failed). Skill F1 {s['mean_skill_f1']}. PII leaks: {s['cvs_with_pii_leak']}.")
    print(f"Tier agreement {s['tier_correct']}/{m}. Ranking pairs {s['ranking_pairs_correct']}/{s['ranking_pairs_total']}.")
    print(f"Report written to {md_path} and {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
