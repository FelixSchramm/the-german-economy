# Serving-API (FastAPI + uvicorn). Liest die DuckDB-Datei read-only vom Volume.
FROM python:3.11-slim

WORKDIR /app

COPY deploy/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Nur die Serving-Schicht ins Image kopieren.
COPY deploy/health.py deploy/app.py ./deploy/

ENV WAREHOUSE_DB=/data/warehouse.duckdb
EXPOSE 8000

CMD ["uvicorn", "deploy.app:app", "--host", "0.0.0.0", "--port", "8000"]
