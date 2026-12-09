# TawzeefAI — Team 3 (Recruitment Agent)

The agent lives in `app/agents/` and uses the code structure of the course agent
("full agent from 0"), applied to TawzeefAI. It calls Team 1 (backend + RAG) and Team 2
(CV parser + matcher) through their existing code; their files are not changed.

## How a request flows

```
run_agent (agent/agent_loop.py)
  1. retrieve_memories         memory/memory_store.py   (SQLite, .runtime/agent.db)
  2. create_plan               agent/planner.py         -> which workflow
  3. run the workflow          workflows/*.py           screening, scheduling, policy, status
       └─ execute_tool         tools/tool_gateway.py    validate + authorize + run
            ├─ parse_resume, match_resume              tools/cv_tool.py   -> Team 2 app/tools
            ├─ retrieve_job, get_available_slots, book_slot   tools/hr_tool.py -> Team 1 services
            ├─ retrieve_policy                          tools/rag_tool.py  -> Team 1 app/rag
            └─ audit_log                                core/tracing.py    -> Team 1 audit
  4. save_memory
```

| Folder | What is in it |
|---|---|
| `agent/` | `planner.py` (`create_plan`, `detect_task_type`), `agent_loop.py` (`run_agent`, `run_task`) |
| `config/` | `settings.py`: memory path, step limit, retries, feature flags, shortlist threshold |
| `core/` | `exceptions.py`, `retry.py`, `idempotency.py` (no double booking), `tracing.py` (audit log) |
| `data/` | `mock_data.py`: jobs, slots and policies for offline mode |
| `langchain_layer/` | `hr_tools.py` (the gateway tools as LangChain tools), `prompt.py`, `model.py` (Ollama) |
| `memory/` | `memory_store.py`: SQLite memories + `CandidateMemoryStore` (application status) |
| `tools/` | `tool_gateway.py` (`TOOL_REGISTRY`, `TOOL_SCHEMAS`, `execute_tool`), `cv_tool.py`, `hr_tool.py`, `rag_tool.py`, `adapters.py` |
| `workflows/` | `screening_workflow.py`, `scheduling_workflow.py`, `policy_workflow.py`, `status_workflow.py`, `common.py` |
| `main.py` | chat with the agent in the terminal |

The API is in `app/api/agent.py`: `POST /api/v1/agent/run`, `POST /api/v1/agent/screen/{application_id}`
(HR only) and `GET /api/v1/agent/memory/me`.

## Run it

```bash
pip install -e ".[dev]"
python -m pytest tests/test_agent_team3.py tests/unit/test_agent_structure.py tests/unit/test_tools_agent_contract.py
python scripts/demo_agent.py          # 6 end-to-end scenarios, no database needed
python -m app.agents.main             # chat with the agent
```

## Feature flags (environment variables)

| Variable | Default | `false` means |
|---|---|---|
| `AGENT_USE_MOCK_RAG` | `false` | `true` = offline demo policy answers instead of the Team 1 RAG |
| `AGENT_USE_MOCK_SCHEDULING` | `false` | `true` = demo slots instead of the Team 1 database |
| `AGENT_USE_MOCK_BACKEND` | `false` | `true` = demo jobs when no database session is given |
| `AGENT_USE_MOCK_AI` | `false` | `true` = fake CV parsing/matching instead of the Team 2 tools |

Inside the API the agent always gets the database session, so jobs and the audit log are real there.
`AGENT_DEBUG=true` prints each step of the agent loop.

The defaults are the **real** RAG, database and CV tools. `scripts/demo_agent.py` and `python -m app.agents.main` run without a database, so they switch the demo flags on for themselves.

## Planning and memory

- **Multi-step plans:** `planner.py` finds every task in a request, in the order it is asked, up to 3 steps. "What is my status and show interview slots?" becomes `candidate_status -> interview_scheduling`; the API returns a `plan` and a `steps` list with each step's result. A CV + job always starts with screening, which can continue to booking after the candidate confirms a slot.
- **Persistent memory:** each candidate's status, role, match summary and booked slot are stored in SQLite (`AGENT_DATABASE_PATH`, a Docker volume in `compose.yaml`), so they survive restarts and are shared by API workers. The chat history of questions is stored in the same file.
- **Streamlit:** the *Recruitment Agent* page (`ui/pages/4_Recruitment_Agent.py`) is a chat over `POST /api/v1/agent/run` with the agent memory in the sidebar and the decision trace in an expander.
