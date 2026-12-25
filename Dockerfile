FROM docker.m.daocloud.io/library/python:3.11-slim

WORKDIR /app

# 安装构建依赖（sqlite3 可选）
RUN apt-get update && apt-get install -y --no-install-recommends \
    sqlite3 && rm -rf /var/lib/apt/lists/*

COPY requirements-lite.txt .
RUN pip install --no-cache-dir -r requirements-lite.txt

COPY . .

ENV PORT=8080
ENV MEDICAL_DB_PATH=/tmp/medical/patients.db
ENV MEDICAL_SEED_DEMO=true
ENV RAG_MODE=lexical
ENV RAG_ALLOW_MODEL_DOWNLOAD=false

EXPOSE 8080

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]