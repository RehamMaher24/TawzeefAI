"""The agent's course structure: planner -> agent loop -> workflows -> Tool Gateway -> tools,
with SQLite memory and the LangChain tool layer."""

import pytest

from app.agents.agent.agent_loop import run_agent
from app.agents.agent.planner import create_plan
from app.agents.config import settings
from app.agents.core.exceptions import AuthorizationError, ToolNotFoundError, ToolValidationError
from app.agents.core.idempotency import reset_booked_slots
from app.agents.langchain_layer.hr_tools import build_hr_tools
from app.agents.memory.memory_store import (
    CandidateMemoryStore,
    clear_memory,
    initialize_database,
    retrieve_memories,
    save_memory,
)
from app.agents.tools.tool_gateway import TOOL_REGISTRY, TOOL_SCHEMAS, execute_tool

pytestmark = pytest.mark.usefixtures("offline_agent")


@pytest.fixture(autouse=True)
def agent_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_PATH", tmp_path / "agent.db")
    initialize_database()
    reset_booked_slots()


def test_create_plan_picks_the_workflow():
    assert create_plan("book an interview", "c1") == [
        {"workflow": "interview_scheduling", "arguments": {"user_id": "c1", "message": "book an interview"}}
    ]
    assert create_plan("what is the leave policy", "e1")[0]["workflow"] == "policy_qa"
    assert create_plan("what is my status", "c1")[0]["workflow"] == "candidate_status"
    assert create_plan("", "c1", context={"resume_path": "cv.pdf", "job_id": "job_01"})[0]["workflow"] == (
        "candidate_screening"
    )
    assert create_plan("anything", "c1", task_type="policy_qa")[0]["workflow"] == "policy_qa"
    with pytest.raises(ValueError):
        create_plan("hi", "c1", task_type="delete_everything")


def test_run_agent_runs_the_workflow_and_saves_memory():
    mem = CandidateMemoryStore()
    out = run_agent("what is my status", "c1", memory=mem)
    assert out["status"] == "success" and out["steps"] == 1
    assert out["result"]["status"] == "SUCCESS"
    assert retrieve_memories("c1")[0]["content"] == "what is my status"


def test_run_agent_applies_roles():
    mem = CandidateMemoryStore()
    assert run_agent("what is the leave policy", "c1", memory=mem)["result"]["status"] == "UNAUTHORIZED"
    allowed = run_agent("what is the leave policy", "e1", user_role="employee", memory=mem)
    assert allowed["result"]["status"] == "SUCCESS" and allowed["result"]["sources"]


def test_gateway_runs_registered_tools():
    assert set(TOOL_REGISTRY) == set(TOOL_SCHEMAS) == {
        "parse_resume", "match_resume", "retrieve_job", "retrieve_policy",
        "get_available_slots", "book_slot", "audit_log",
    }
    out = execute_tool("get_available_slots", {}, "c1")
    assert out["status"] == "success" and out["tool"] == "get_available_slots" and out["data"]
    job = execute_tool("retrieve_job", {"job_id": "job_01"}, "c1")["data"]
    assert job["title"] == "Machine Learning Engineer"


def test_gateway_validation():
    with pytest.raises(ToolNotFoundError):
        execute_tool("delete_everything", {}, "c1")
    with pytest.raises(ToolValidationError):
        execute_tool("get_available_slots", ["not", "a", "dict"], "c1")
    with pytest.raises(ToolValidationError):
        execute_tool("retrieve_job", {}, "c1")
    with pytest.raises(ToolValidationError):
        execute_tool("parse_resume", {"file_path": "  "}, "c1")
    with pytest.raises(ToolValidationError):
        execute_tool("retrieve_job", {"job_id": "job_01", "password": "x"}, "c1")


def test_gateway_authorization():
    with pytest.raises(AuthorizationError):
        execute_tool("get_available_slots", {}, "")
    with pytest.raises(AuthorizationError):
        execute_tool("retrieve_policy", {"question": "leave?"}, "c1", "candidate")
    assert execute_tool("retrieve_policy", {"question": "leave?"}, "e1", "employee")["data"]["supported"]
    with pytest.raises(AuthorizationError):
        execute_tool("book_slot", {"slot_id": "SLOT-101", "candidate_id": "c2"}, "c1", "candidate")
    booked = execute_tool("book_slot", {"slot_id": "SLOT-101", "candidate_id": "c2"}, "hr1", "hr_recruiter")
    assert booked["data"]["candidate_id"] == "c2"


def test_sqlite_memory_newest_first_and_per_user():
    save_memory("CAND001", "episodic", "Applied for ML Engineer")
    save_memory("CAND001", "semantic", "Prefers English responses")
    save_memory("CAND002", "episodic", "Asked for interview slots")
    assert [m["content"] for m in retrieve_memories("CAND001")] == [
        "Prefers English responses",
        "Applied for ML Engineer",
    ]
    assert clear_memory("CAND001") == 2
    assert retrieve_memories("CAND001") == []
    assert len(retrieve_memories("CAND002")) == 1


def test_langchain_tools_go_through_the_gateway():
    tools = {t.name: t for t in build_hr_tools("e1", "employee")}
    assert set(tools) == {"get_available_slots", "retrieve_job", "retrieve_policy"}
    assert tools["get_available_slots"].invoke({})["data"]
    assert tools["retrieve_policy"].invoke({"question": "vacation leave"})["data"]["supported"]
    with pytest.raises(AuthorizationError):
        build_hr_tools("c1")[2].invoke({"question": "vacation leave"})


def test_planner_builds_a_multi_step_plan_for_compound_requests():
    from app.agents.agent.planner import create_plan, detect_task_types

    assert detect_task_types("What is my application status and can I book an interview?") == [
        "candidate_status",
        "interview_scheduling",
    ]
    plan = create_plan("Show my status then schedule an interview", "c1")
    assert [step["workflow"] for step in plan] == ["candidate_status", "interview_scheduling"]
    assert create_plan("vacation policy", "c1")[0]["workflow"] == "policy_qa"
    assert [s["workflow"] for s in create_plan("", "c1", context={"resume_path": "x.pdf", "job_id": "j"})] == [
        "candidate_screening"
    ]


def test_compound_request_runs_every_step_and_keeps_memory():
    from app.agents.agent.agent_loop import run_agent
    from app.agents.memory.memory_store import SQLiteCandidateMemoryStore

    store = SQLiteCandidateMemoryStore()
    output = run_agent(
        "What is my status and show me interview slots", "cand-multi", user_role="candidate", memory=store
    )
    assert output["status"] == "success"
    assert output["plan"] == ["candidate_status", "interview_scheduling"]
    assert len(output["observations"]) == 2
    # candidate state is stored in SQLite and survives a "restart" (a new store object)
    store.update("cand-multi", status="shortlisted")
    assert SQLiteCandidateMemoryStore().get("cand-multi")["status"] == "shortlisted"
