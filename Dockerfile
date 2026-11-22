FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
ENV ANONYMIZED_TELEMETRY=FALSE

RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --create-home --home-dir /home/app app
WORKDIR /app

COPY pyproject.toml requirements.lock.txt ./
RUN python -m pip install --no-cache-dir -r requirements.lock.txt
COPY . .

RUN python -m pip install --no-cache-dir --no-deps . && mkdir -p /app/.runtime/chroma /app/.runtime/models /app/.runtime/uploads && chown -R app:app /app/.runtime /home/app
USER app
EXPOSE 8000 8501
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
