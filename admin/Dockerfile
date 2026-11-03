# Multi-stage build: CI builds --target test first, then --target production.
FROM python:3.14-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM base AS test
RUN uv sync --frozen --no-install-project
COPY . .
RUN uv sync --frozen
ENTRYPOINT ["uv", "run", "--frozen", "pytest", "-q", "-p", "no:cacheprovider"]

FROM base AS production
RUN uv sync --frozen --no-dev --no-install-project
COPY app/ ./app/
RUN uv sync --frozen --no-dev \
    && useradd --system --uid 10001 --no-create-home appuser
USER appuser
EXPOSE 9090
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9090/healthz', timeout=4)"]
# --timeout: large uploads (audio up to ADMIN_UPLOAD_MAX_MB) are passed on to the backend.
CMD ["gunicorn", "--bind", "0.0.0.0:9090", "--workers", "2", "--timeout", "600", "app:create_app()"]
