FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir uv && useradd --create-home app \
    && install -d -o app -g app -m 700 /var/lib/enlace/comprobantes
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

FROM base AS dev
RUN uv sync --frozen --no-cache
COPY tests ./tests
USER app

FROM base AS runtime
USER app
