"""HR Screening Results page (Team 2).

Shows candidates ranked by match score, with the reasons and evidence behind each score,
and lets HR record a decision (shortlist or reject) through Team 1's API.

Modes (environment variable HR_UI_USE_MOCK):
  true  (default)  practice mode: no login, nothing is sent; the page shows what WOULD be sent.
  false            live mode: needs an HR sign-in from the main page. Decisions are sent to the
                   backend for the application ID shown in the form.

The match results themselves still come from ui/mock_data/screening_results.json in both modes,
because the backend has no endpoint that returns stored results yet. Create the file with
`python scripts/make_demo_results.py`, or have the workflow write real application IDs into it.

Each item in the file wraps a MatchResult:
  {"application_id", "candidate_label", "job_title", "result": <MatchResult>}
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:  # lets `from ui... import` work however Streamlit is started
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from ui.api_client import ApiError  # noqa: E402
from ui.decision_flow import DecisionError, disagrees_with_ai, execute_decision, plan_decision  # noqa: E402
from ui.hr_client import HRClient  # noqa: E402

MOCK_FILE = ROOT / "ui" / "mock_data" / "screening_results.json"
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

token = None
if not USE_MOCK:
    user = st.session_state.get("user")
    token = st.session_state.get("access_token")
    if user is None or not token:
        st.warning("Please sign in from the main page first.")
        st.stop()
    if getattr(user, "role", None) not in HR_ROLES:
        st.error("Only HR staff can view screening results.")
        st.stop()


@st.cache_data
def load_results() -> list[dict]:
    with open(MOCK_FILE, encoding="utf-8") as f:
        return json.load(f)


results = load_results()
if not results:
    st.info("No screening results yet.")
    st.stop()

# ---- Sidebar filters ----
st.sidebar.header("Filters")
st.sidebar.caption("Practice mode: nothing is sent to the backend" if USE_MOCK else "Live mode: decisions are sent to the backend")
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

# ---- Decision ----
st.divider()
st.subheader("Record your decision")
key = item["application_id"]
if USE_MOCK:
    st.info("Practice mode: nothing is sent. After you press the button you will see what would be sent.")

decision_label = st.radio("Decision", ["Shortlist", "Reject"], horizontal=True, key=f"decision_{key}")
decision = decision_label.lower()
overriding = disagrees_with_ai(res["recommendation"], decision)
if overriding:
    st.warning(
        f"The AI recommendation is '{res['recommendation']}'. You are going against it, "
        "so a reason is required and it is saved with the decision."
    )
note = st.text_area("Reason (required)" if overriding else "Note (optional)", key=f"note_{key}")
app_id = key
if not USE_MOCK:
    app_id = st.text_input("Backend application ID", value=key, key=f"appid_{key}")
    st.caption("The ID must belong to a real application in the backend.")

if st.button("Record decision", type="primary", key=f"submit_{key}"):
    if USE_MOCK:
        try:
            plan = plan_decision(res, decision, note, "applied")
        except ValueError as exc:
            st.error(str(exc))
        else:
            steps = " then ".join(status for status, _ in plan.status_steps) or "no status change"
            st.success(f"Practice only. A real decision would save the screening and set the status: {steps}.")
            with st.expander("What would be sent"):
                st.json(plan.screening)
    else:
        try:
            out = execute_decision(HRClient(), token, app_id, res, decision, note)
        except DecisionError as exc:
            (st.warning if exc.screening_saved else st.error)(exc.message)
        except (ApiError, RuntimeError, ValueError) as exc:
            st.error(getattr(exc, "message", str(exc)))
        else:
            st.success(f"Decision recorded. Status changed from '{out['previous_status']}' to '{out['final_status']}'.")
