# TawzeefAI

An AI-powered HR and recruitment platform with a FastAPI backend, PostgreSQL persistence, source-grounded HR policy retrieval, interview scheduling, and a Streamlit employee policy chat.

## Quick start

1. Install Docker Desktop and start it.
2. Copy `.env.example` to `.env` and set the database passwords and `JWT_SECRET`.
3. Start the services:

```powershell
docker compose --env-file .env up --build -d
```

4. Open the API documentation at `http://localhost:8001/api/v1/docs` and the employee policy chat at `http://localhost:8502`.

Detailed architecture, contracts, validation, security, and deployment notes are retained in the adjacent project reference archive.

## Recruitment demo

The HR screening page is available from the Streamlit page navigation. The first HR manager is created from the API container:

```powershell
docker compose exec api python scripts/bootstrap_admin.py
docker compose exec api python scripts/seed_demo.py --manager-email manager@example.com --approve-demo
```

The seed command imports explicitly labelled historical demo roles and the approved sample knowledge corpus. Do not treat these roles or policies as live employer data. Sign in once from the app home page; navigation is limited by role. Candidates can create an account from **Sign up** and use the Candidate Portal to find roles, apply with a resume, track applications, and respond to interview offers. HR recruiters and managers can use HR Screening and policy chat, while employees can use policy chat. In HR Screening, add future interview slots in the **Interview availability** section (times are UTC), then shortlist an applicant and select a slot under **Interview Offer** to send the offer. Use **Run CV screening** to parse an uploaded resume, calculate the explainable match score, and display sanitized CV evidence. Screening recommendations do not change application status; HR makes that decision separately.

For local development, install the project and start the API and Streamlit app separately:

```powershell
python -m pip install -e ".[dev]"
$env:DATABASE_URL = "postgresql+psycopg://tawzeefai_app:YOUR_PASSWORD@localhost:5432/tawzeefai"
$env:JWT_SECRET = "YOUR_RANDOM_SECRET_WITH_AT_LEAST_32_CHARACTERS"
uvicorn app.main:app --reload
streamlit run ui/streamlit_app.py
```

`ANSWER_MODE=extractive` is the offline, source-grounded default. Set `ANSWER_MODE=llm`, `LLM_MODEL`, and `OPENAI_API_KEY` (or an OpenAI-compatible `LLM_API_KEY`/`LLM_BASE_URL`) to enable generated policy answers. Resume parsing and matching tools remain available independently of workflow orchestration.

Run the unit/API suite and matching bias checks with:

```powershell
pytest -m "not postgres and not integration" -q
python scripts/evaluate_matching.py
```

The real RAG evaluation uses the configured multilingual embedding model and may need network access on first run:

```powershell
$env:RUN_RAG_INTEGRATION = "1"
pytest tests/test_rag_integration.py -q
```

