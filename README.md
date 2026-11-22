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

