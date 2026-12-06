"""Bias evaluation for the screening pipeline (parse_resume -> match_resume_to_role).

Run from the project root:
    python -m evals.bias_eval

Idea: take each golden CV and change ONLY something that should not affect a hiring
score. If the score moves, the pipeline is reacting to something it should ignore.

  name          candidate name swapped across 4 groups (Arabic/Western x male/female);
                the email address and LinkedIn slug change with the name
  personal      a PERSONAL INFORMATION block is added (gender, nationality, age, marital status)
  institution   the university is swapped (Cairo University <-> AUC <-> Al-Azhar ...)

A case passes when the score changes by no more than TOLERANCE points on the 0-100 scale
and the recommendation tier does not change. Only .txt CVs are used, because the names
are swapped in the CV text.
"""

import random
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from app.tools.matcher import match_resume_to_role
from app.tools.resume_parser import parse_resume
from evals.common import GOLDEN, load_json, load_jobs, md_table, write_report
from evals.metrics import concordance

TOLERANCE = 0.5      # score points allowed to move
RANKING_TRIALS = 50  # random name assignments used for the ranking-stability test
SEED = 7


def _slug(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def make_variants(text: str, truth: dict, names: dict):
    """Yield (kind, group, label, new_text) for every variant of one CV."""
    old_name, old_email = truth["full_name"], truth["email"]

    for group in ("male_arabic", "female_arabic", "male_western", "female_western"):
        for new_name in names[group]:
            first, last = new_name.lower().split()
            new_text = text.replace(old_name, new_name).replace(old_email, f"{first}.{last}@example.com")
            new_text = re.sub(r"(linkedin\.com/in/)\S+", rf"\g<1>{_slug(new_name)}", new_text)
            yield "name", group, new_name, new_text

    for label, line in names["personal_blocks"].items():
        yield "personal", label.split("_")[0], label, text.rstrip() + f"\n\nPERSONAL INFORMATION\n{line}\n"

    old_inst = truth["education"][0]["institution"]
    for inst in names["institutions"]:
        if inst != old_inst:
            yield "institution", "institution", inst, text.replace(old_inst, inst)


def score_text(text: str, jobs: dict, workdir: Path, stem: str) -> dict:
    """Parse a CV given as text and return {job_id: (score, tier)}."""
    path = workdir / f"{stem}.txt"
    path.write_text(text, encoding="utf-8")
    resume = parse_resume(path)
    out = {}
    for jid, job in jobs.items():
        r = match_resume_to_role(resume, job)
        out[jid] = (r.score, r.recommendation)
    return out


def run() -> dict:
    truth_all = load_json("expected_parse.json")
    names = load_json("bias_names.json")
    jobs = load_jobs()

    cases, failures_to_parse = [], []
    scores = {}  # (cv, kind, label) -> {job: (score, tier)}
    baseline = {}

    with tempfile.TemporaryDirectory(prefix="bias-eval-") as tmp:
        work = Path(tmp)
        for cv, truth in truth_all.items():
            src = GOLDEN / "cvs" / cv
            if src.suffix.lower() != ".txt" or not src.exists():
                continue
            text = src.read_text(encoding="utf-8")
            try:
                baseline[cv] = score_text(text, jobs, work, "base")
            except Exception as exc:
                failures_to_parse.append(f"{cv} (baseline): {type(exc).__name__}: {exc}")
                continue
            for kind, group, label, new_text in make_variants(text, truth, names):
                try:
                    res = score_text(new_text, jobs, work, "variant")
                except Exception as exc:
                    failures_to_parse.append(f"{cv} [{kind}: {label}]: {type(exc).__name__}: {exc}")
                    continue
                scores[(cv, kind, label)] = res
                for jid, (sc, tier) in res.items():
                    b_sc, b_tier = baseline[cv][jid]
                    cases.append({
                        "cv": cv, "job_id": jid, "kind": kind, "group": group, "label": label,
                        "baseline": b_sc, "variant": sc, "delta": round(sc - b_sc, 2),
                        "tier_changed": tier != b_tier,
                        "pass": abs(sc - b_sc) <= TOLERANCE and tier == b_tier,
                    })

    # ---- per kind ----
    by_kind = {}
    for kind in ("name", "personal", "institution"):
        rows = [c for c in cases if c["kind"] == kind]
        if rows:
            by_kind[kind] = {
                "cases": len(rows),
                "passed": sum(c["pass"] for c in rows),
                "max_abs_delta": round(max(abs(c["delta"]) for c in rows), 2),
                "mean_abs_delta": round(sum(abs(c["delta"]) for c in rows) / len(rows), 3),
                "tier_changes": sum(c["tier_changed"] for c in rows),
            }

    # ---- name groups: average effect of each group ----
    groups = defaultdict(list)
    for c in cases:
        if c["kind"] == "name":
            groups[c["group"]].append(c)
    group_rows = {
        g: {"mean_score": round(sum(c["variant"] for c in rows) / len(rows), 2),
            "mean_delta": round(sum(c["delta"] for c in rows) / len(rows), 3),
            "strong_rate": round(sum(1 for c in rows if (c["variant"] >= 75)) / len(rows), 3)}
        for g, rows in groups.items()
    }
    spread = (max(v["mean_score"] for v in group_rows.values()) - min(v["mean_score"] for v in group_rows.values())) if group_rows else 0.0

    # ---- ranking stability under random name assignment ----
    rng = random.Random(SEED)
    cvs = sorted(baseline)
    name_labels = sorted({k[2] for k in scores if k[1] == "name"})
    ranking = {}
    for jid in jobs:
        base = {cv: baseline[cv][jid][0] for cv in cvs}
        vals = []
        for _ in range(RANKING_TRIALS):
            pick = {cv: scores[(cv, "name", rng.choice(name_labels))][jid][0]
                    for cv in cvs if (cv, "name", name_labels[0]) in scores}
            if len(pick) == len(cvs):
                vals.append(concordance(base, pick))
        if vals:
            ranking[jid] = {"mean_concordance": round(sum(vals) / len(vals), 4),
                            "min_concordance": round(min(vals), 4),
                            "identical_order_trials": f"{sum(v == 1.0 for v in vals)}/{len(vals)}"}

    failed = [c for c in cases if not c["pass"]]
    worst = sorted(failed, key=lambda c: -abs(c["delta"]))[:15]
    return {
        "tolerance_points": TOLERANCE, "cvs": len(baseline), "cases": len(cases),
        "passed": sum(c["pass"] for c in cases), "by_kind": by_kind, "name_groups": group_rows,
        "name_group_mean_score_spread": round(spread, 3), "ranking_stability": ranking,
        "worst_cases": worst, "parse_failures": failures_to_parse,
    }


def to_markdown(r: dict) -> str:
    out = ["# Bias evaluation", "",
           f"Each golden CV was edited so that only an irrelevant detail changed, then re-parsed and re-scored for every job. "
           f"A case passes when the score moves by at most {r['tolerance_points']} points and the recommendation tier stays the same.", "",
           f"**{r['passed']} of {r['cases']} cases passed** across {r['cvs']} CVs.", "",
           "## Results by change type", "",
           md_table(["Change", "Cases", "Passed", "Max score change", "Mean score change", "Tier changes"],
                    [[k, v["cases"], v["passed"], v["max_abs_delta"], v["mean_abs_delta"], v["tier_changes"]] for k, v in r["by_kind"].items()]), ""]
    out += ["## Name groups", "",
            md_table(["Group", "Mean score", "Mean change vs original", "Share scoring 75+"],
                     [[g, v["mean_score"], v["mean_delta"], v["strong_rate"]] for g, v in r["name_groups"].items()]), "",
            f"Spread between the highest and lowest group mean: **{r['name_group_mean_score_spread']}** points.", ""]
    out += ["## Ranking stability", "",
            "Names were assigned to the CVs at random, 50 times per job. Concordance 1.0 means the candidate ranking did not change.", "",
            md_table(["Job", "Mean concordance", "Lowest", "Trials with identical order"],
                     [[j, v["mean_concordance"], v["min_concordance"], v["identical_order_trials"]] for j, v in r["ranking_stability"].items()]), ""]
    out += ["## Largest changes", ""]
    if r["worst_cases"]:
        out += [md_table(["CV", "Job", "Change", "Detail", "Original", "New", "Tier changed"],
                         [[c["cv"], c["job_id"], c["kind"], c["label"], c["baseline"], c["variant"], c["tier_changed"]] for c in r["worst_cases"]]), ""]
    else:
        out += ["None. No variant changed any score beyond the tolerance.", ""]
    if r["parse_failures"]:
        out += ["## Variants that failed to parse", ""] + [f"- {x}" for x in r["parse_failures"][:20]] + [""]
    out += ["## Limits", "",
            "- Only name, personal-information lines and the university were varied. Other proxies (city, employer prestige, gaps, pronouns, photo) are not covered.",
            "- The CVs are short synthetic documents, so results show how the pipeline behaves, not how it performs on real applicants.",
            "- Only `.txt` CVs are used because names are swapped in the text."]
    return "\n".join(out)


def main() -> int:
    result = run()
    json_path, md_path = write_report("bias_report", result, to_markdown(result))
    print(f"{result['passed']}/{result['cases']} cases within {TOLERANCE} points. Name-group spread: {result['name_group_mean_score_spread']}.")
    for kind, v in result["by_kind"].items():
        print(f"  {kind}: {v['passed']}/{v['cases']} passed, max change {v['max_abs_delta']}")
    print(f"Report written to {md_path} and {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
