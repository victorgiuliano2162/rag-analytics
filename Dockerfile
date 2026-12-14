FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ARG UID=1000
ARG GID=1000

RUN groupadd -g "${GID}" appuser \
    && useradd -m -u "${UID}" -g "${GID}" -s /bin/bash appuser

WORKDIR /app

COPY pyproject.toml uv.lock README.md 00-visao-geral.md ./
COPY src ./src
COPY migrations ./migrations

RUN uv sync --frozen --no-dev \
    && mkdir -p /app/corpus /app/build \
    && chown -R appuser:appuser /app

ENV PATH="/app/.venv/bin:$PATH"

USER appuser

EXPOSE 8000

CMD ["rag", "serve", "--host", "0.0.0.0", "--port", "8000"]
