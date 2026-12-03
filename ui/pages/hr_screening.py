"""HR Screening Results page (Team 2).

Shows candidates ranked by match score, with the reasons and evidence behind
each score. Uses the MatchResult schema from app/schemas/match.py.

Data source:
  HR_UI_USE_MOCK=true  (default) -> reads ui/mock_data/screening_results.json
  HR_UI_USE_MOCK=false           -> needs an HR login and Team 1's screening
                                    endpoint (not available yet, see load_results)

Each item in the data is a wrapper around the MatchResult:
  {"application_id", "candidate_label", "job_title", "result": <MatchResult>}
The wrapper exists because MatchResult has no candidate/application id.
"""

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

MOCK_FILE = Path(__file__).resolve().parent.parent / "mock_data" / "screening_results.json"
USE_MOCK = os.getenv("HR_UI_USE_MOCK", "true").lower() == "true"
HR_ROLES = {"hr_recruiter", "hr_manager"}
RECOMMENDATION_COLORS = {"strong": "green", "possible": "orange", "weak": "red"}
SUB_SCORE_LABELS = {
    "skills": "Skills",
    "experience": "Experience",
    "education": "Education",
    "text_similarity": "Text similarity",
}

st.set_page_config(page_title="HR Screening - TawzeefAI", layout="wide")
st.title("HR Screening Results")
st.caption("Candidates ranked by match score, with the reasons and evidence behind each score.")


def load_results() -> list[dict]:
    if USE_MOCK:
        with open(MOCK_FILE, encoding="utf-8") as f:
            return json.load(f)

    user = st.session_state.get("user")
    if user is None:
        st.warning("Please sign in from the main page first.")
        st.stop()
    if getattr(user, "role", None) not in HR_ROLES:
        st.error("Only HR staff can view screening results.")
        st.stop()
    # TODO: call Team 1's screening endpoint through ui/api_client.py once it exists.
    st.info("The backend screening endpoint is not available yet. Set HR_UI_USE_MOCK=true to use sample data.")
    st.stop()


results = load_results()
if not results:
    st.info("No screening results yet.")
    st.stop()

# ---- Sidebar filters ----
st.sidebar.header("Filters")
if USE_MOCK:
    st.sidebar.caption("Demo results: real tool output on the fake golden CVs")
jobs = {}
for item in results:
    jobs[item["result"]["job_id"]] = item.get("job_title", item["result"]["job_id"])
job_id = st.sidebar.selectbox("Job", list(jobs), format_func=lambda j: f"{jobs[j]} ({j})")
min_score = st.sidebar.slider("Minimum score", 0, 100, 0)
recs = st.sidebar.multiselect("Recommendation", ["strong", "possible", "weak"], default=["strong", "possible", "weak"])
only_complete = st.sidebar.checkbox("Only candidates with no missing required skills")
sort_by = st.sidebar.radio("Sort by", ["Score (high to low)", "Score (low to high)", "Fewest missing skills"])

filtered = [
    r for r in results
    if r["result"]["job_id"] == job_id
    and r["result"]["score"] >= min_score
    and r["result"]["recommendation"] in recs
    and (not only_complete or not r["result"]["missing_skills"])
]
if sort_by == "Score (high to low)":
    filtered.sort(key=lambda r: r["result"]["score"], reverse=True)
elif sort_by == "Score (low to high)":
    filtered.sort(key=lambda r: r["result"]["score"])
else:
    filtered.sort(key=lambda r: (len(r["result"]["missing_skills"]), -r["result"]["score"]))

# ---- Ranking table ----
st.subheader(f"{len(filtered)} candidate(s) for {jobs[job_id]}")
if not filtered:
    st.warning("No candidates match the current filters.")
    st.stop()

table = pd.DataFrame(
    {
        "Rank": range(1, len(filtered) + 1),
        "Candidate": [r["candidate_label"] for r in filtered],
        "Score": [r["result"]["score"] for r in filtered],
        "Recommendation": [r["result"]["recommendation"].title() for r in filtered],
        "Missing skills": [", ".join(r["result"]["missing_skills"]) or "-" for r in filtered],
    }
)
st.dataframe(
    table,
    hide_index=True,
    column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.1f")},
)

# ---- Detail view ----
st.subheader("Why this score?")
labels = [r["candidate_label"] for r in filtered]
selected = st.selectbox("Candidate", labels)
item = next(r for r in filtered if r["candidate_label"] == selected)
res = item["result"]

left, right = st.columns([1, 2])
with left:
    color = RECOMMENDATION_COLORS.get(res["recommendation"], "gray")
    st.metric("Match score", f"{res['score']:.1f} / 100")
    st.markdown(f"Recommendation: :{color}[**{res['recommendation'].title()}**]")
    st.markdown("**Reasons**")
    for reason in res["reasons"]:
        st.markdown(f"- {reason}")
    if res["sub_scores"]:
        st.markdown("**Score breakdown** (0 to 1)")
        breakdown = pd.DataFrame(
            {"Part": [SUB_SCORE_LABELS.get(k, k) for k in res["sub_scores"]], "Value": list(res["sub_scores"].values())}
        ).set_index("Part")
        st.bar_chart(breakdown)
with right:
    st.markdown("**Skills**")
    if res["matched_skills"]:
        st.success("Matched: " + ", ".join(res["matched_skills"]))
    if res["missing_skills"]:
        st.error("Missing: " + ", ".join(res["missing_skills"]))
    if not res["matched_skills"] and not res["missing_skills"]:
        st.info("No skill requirements were checked for this job.")
    st.markdown("**Evidence from the CV**")
    if res["evidence"]:
        for ev in res["evidence"]:
            snippet = ev["cv_snippet"] or "(no matching text found)"
            st.markdown(f"- **{ev['criterion']}**: {snippet}")
    else:
        st.info("No evidence was returned for this candidate.")
