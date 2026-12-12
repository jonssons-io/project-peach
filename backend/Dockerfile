# ── Build stage ─────────────────────────────────────────
FROM python:3.12-slim AS builder

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.10.4 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Install dependencies, including the dev group for datamodel-codegen
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Copy application code, the OpenAPI contract and scripts
COPY app/ app/
COPY openapi/ openapi/
COPY scripts/ scripts/

# Generate Pydantic models from the contract, then drop the dev group from the virtual environment
RUN ./scripts/generate-models.sh && \
    uv sync --frozen --no-install-project --no-dev

# ── Runtime stage ───────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Run as an unprivileged user
RUN useradd --system --uid 10001 --no-create-home peach

# Copy the virtual environment from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application code (including the generated models)
COPY --from=builder /app/app /app/app
COPY --from=builder /app/openapi /app/openapi
COPY scripts/run-api.sh scripts/healthcheck.py /app/scripts/
RUN chmod +x /app/scripts/run-api.sh

# Add venv to PATH
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# The build, reported by GET /health: the image tag sha-<12>, passed by CI. Last, so a new value rebuilds nothing else.
ARG APP_VERSION=local
ENV APP_VERSION=${APP_VERSION}

USER peach

EXPOSE 8000

CMD ["/app/scripts/run-api.sh"]
