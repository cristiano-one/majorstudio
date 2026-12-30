# syntax=docker/dockerfile:1

# Imagem de produção da API (FastAPI + uv).
# Contexto de build: ./services/api

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS builder

COPY --from=uv /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/services/api/.venv

# Mantém a mesma profundidade relativa do monorepo (services/api) esperada por
# app/core/config.py (BASE_DIR.parents[1] = raiz do projeto).
WORKDIR /app/services/api

# Instala apenas as dependências de runtime (sem dev) em uma camada cacheável.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Código da aplicação, migrations e configuração do Alembic.
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/services/api/.venv/bin:$PATH" \
    PORT=8000

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --home-dir /app/services/api --shell /usr/sbin/nologin app \
    && mkdir -p /app/services/api \
    && chown app:app /app/services/api

WORKDIR /app/services/api

COPY --from=builder --chown=app:app /app/services/api/.venv /app/services/api/.venv
COPY --from=builder --chown=app:app /app/services/api/alembic.ini /app/services/api/alembic.ini
COPY --from=builder --chown=app:app /app/services/api/migrations /app/services/api/migrations
COPY --from=builder --chown=app:app /app/services/api/app /app/services/api/app

USER app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
