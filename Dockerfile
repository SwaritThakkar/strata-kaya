# Strata backend: REST API (:$PORT, default 8000) + MCP streamable HTTP (:8001) in one process.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY strata ./strata
COPY eval ./eval
COPY data ./data
COPY .cache/extract ./.cache/extract
COPY .cache/ask ./.cache/ask
RUN uv sync --frozen --no-dev

# Replay the demo project on first use; keep the graph DB on a writable (ideally persistent) path.
ENV STRATA_AUTO_REPLAY=1 \
    STRATA_DB_DIR=/tmp/strata-db \
    STRATA_CORS_ORIGINS=https://strata-kaya.vercel.app,http://localhost:5173 \
    PORT=8000
RUN mkdir -p /tmp/strata-db
EXPOSE 8000 8001

# GEMINI_API_KEY comes from the environment (never baked into the image). Without it, cached reads + rules still work.
CMD ["sh", "-c", "uv run --no-dev strata serve --host 0.0.0.0 --api-port ${PORT} --mcp-port 8001"]
