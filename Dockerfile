FROM node:24.13.0-bookworm-slim AS web
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --engine-strict --strict-peer-deps --no-audit --no-fund
COPY backend/pyproject.toml /src/backend/
COPY frontend/ ./
RUN npm run typecheck && npm run build

FROM python:3.14-slim-bookworm AS deps
WORKDIR /srv
RUN python -m pip install --no-cache-dir uv==0.11.16
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-build --no-python-downloads --no-cache && uv pip check

FROM python:3.14-slim-bookworm
WORKDIR /srv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    POLARS_MAX_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 DQP_MODE=production
COPY --from=deps /srv/.venv .venv/
COPY --from=web /src/frontend/dist static/
COPY backend/alembic.ini ./
COPY backend/migrations/ migrations/
COPY backend/app/ app/
USER 10001:10001
EXPOSE 10000
CMD ["python", "-m", "app.release"]
