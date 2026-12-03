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

## Team Members

1. Reham Maher
2. Samaa Hossam
3. Loai Serag
4. Mahetab Mohamed
5. Bassant Fekry
6. Fatma Wael

## Team 2 evaluation

Team 2 provides the golden CV/job dataset, parser and matcher evaluations, bias checks, and HR screening results UI. Run `python -m evals.eval_tools` and `python -m evals.bias_eval` from the project root.

Detailed architecture, contracts, validation, security, and deployment notes are retained in the adjacent project reference archive.
