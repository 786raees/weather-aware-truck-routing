# syntax=docker/dockerfile:1

# Stage 1: build the SPA.
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Django + gunicorn, serving the API and the built SPA from one process.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.15 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PORT=8000
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ ./
# settings.FRONTEND_DIST resolves to ../frontend/dist, the same layout as a local checkout.
COPY --from=frontend /app/frontend/dist /app/frontend/dist
# Precompress (gzip + brotli) so WhiteNoise serves compressed files without runtime cost.
RUN python -m whitenoise.compress /app/frontend/dist
RUN useradd --system --create-home app
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn config.wsgi -k gthread --workers 1 --threads 8 --timeout 30 --bind 0.0.0.0:$PORT"]
