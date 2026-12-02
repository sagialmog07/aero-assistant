# The production image: one container serves the web app and the API (decisions.md D11).

FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY alembic.ini ./
COPY migrations/ migrations/
COPY app/ app/
COPY --from=web /web/dist frontend/dist

ENV PATH="/srv/.venv/bin:$PATH"
RUN useradd --system --no-create-home app
USER app
EXPOSE 8000
# The host chooses the port through PORT. The app writes its own request log, and reads the
# client's address itself (TRUSTED_PROXY_HOPS), so uvicorn does neither.
# MIGRATE_ON_START is for a host with no separate release step (Render's free instances).
CMD ["sh", "-c", "if [ \"$MIGRATE_ON_START\" = true ]; then python -m app.release || exit 1; fi; exec uvicorn app.serve:production --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --no-proxy-headers"]
