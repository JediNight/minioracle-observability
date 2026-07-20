FROM python:3.12-slim

# uv for fast, reproducible installs.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/app/.venv \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install runtime dependencies first (better layer caching).
COPY pyproject.toml ./
RUN uv sync --no-dev --no-install-project

# Copy the application and install it.
COPY app ./app
RUN uv sync --no-dev

EXPOSE 9099

# Plain uvicorn — this is a standalone liveness monitor, no OTel wiring needed.
ENTRYPOINT ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9099"]
