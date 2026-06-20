# --- Build React UI ---
FROM node:20-bookworm-slim AS ui
WORKDIR /app/UI
COPY UI/package.json UI/package-lock.json ./
RUN npm ci
COPY UI/ ./
RUN npm run build

# --- Python runtime ---
FROM python:3.11-bookworm-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY config/ ./config/
COPY --from=ui /app/UI/dist ./UI/dist

RUN pip install --no-cache-dir -e ".[ui]"

ENV PYTHONUNBUFFERED=1
ENV PULSE_DATA_DIR=/data
ENV HF_HOME=/data/.cache/huggingface
ENV TRANSFORMERS_CACHE=/data/.cache/huggingface

EXPOSE 8000
CMD ["sh", "-c", "uvicorn pulse.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
