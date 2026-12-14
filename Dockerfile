FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock README.md 00-visao-geral.md ./
COPY src ./src
COPY migrations ./migrations

RUN uv sync --frozen --no-dev

EXPOSE 8000

CMD ["uv", "run", "rag", "serve", "--host", "0.0.0.0", "--port", "8000"]
