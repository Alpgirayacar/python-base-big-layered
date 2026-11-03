# Multi-stage build: CI builds --target test first, then --target production.
FROM python:3.14-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
# Dependency files first: the slow `uv sync` layer is cached until they change.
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
EXPOSE 8080
# --proxy-headers: behind the reverse proxy, request.client.host is the visitor (rate limits,
# visitor hashes, captcha). Set FORWARDED_ALLOW_IPS to the proxy's address in deploy.
CMD ["uvicorn", "app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
