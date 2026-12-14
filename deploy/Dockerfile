FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
# next/font downloads from Google Fonts at build time and occasionally fails, so retry.
RUN npm run build || npm run build || npm run build

FROM ghcr.io/hydra-db/hydradb:0.5.0

USER root
WORKDIR /argus

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-venv \
    python3-pip \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY core/ ./core/
COPY app/ ./app/
COPY benchmark/ ./benchmark/
COPY deploy/start.sh ./deploy/start.sh
COPY --from=frontend-builder /frontend/out ./frontend/out

RUN python3 -m venv /argus/.venv \
    && /argus/.venv/bin/pip install --no-cache-dir .

ENV LLM_MODEL=openai/gpt-oss-120b \
    FASTEMBED_CACHE_PATH=/argus/.cache/fastembed \
    OMP_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1

RUN /argus/.venv/bin/python -c "from core.retrieve import LocalEmbedder; LocalEmbedder().embed_query('warmup')"

RUN sed -i 's/\r$//' /argus/deploy/start.sh && chmod +x /argus/deploy/start.sh

EXPOSE 8000

ENTRYPOINT ["/argus/deploy/start.sh"]
