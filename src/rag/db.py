"""Gerenciamento de conexões PostgreSQL, pgvector e migrações SQL."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from pgvector.psycopg import register_vector, register_vector_async  # type: ignore[import-untyped]
from psycopg_pool import AsyncConnectionPool, ConnectionPool

from rag._typing import trusted_sql


def configure_sync_conn(conn: psycopg.Connection[Any]) -> None:
    """Registra o tipo vector em uma conexão síncrona (após extensão instalada)."""
    register_vector(conn)


async def configure_async_conn(conn: psycopg.AsyncConnection[Any]) -> None:
    """Registra o tipo vector em uma conexão assíncrona."""
    await register_vector_async(conn)


@contextmanager
def connect_sync(
    database_url: str,
    *,
    with_vector: bool = True,
) -> Generator[psycopg.Connection[Any], None, None]:
    """Abre conexão síncrona pontual para CLI e ingestão."""
    with psycopg.connect(database_url, autocommit=False) as conn:
        if with_vector:
            register_vector(conn)
        yield conn


def create_sync_pool(
    database_url: str,
    min_size: int = 1,
    max_size: int = 5,
) -> ConnectionPool[Any]:
    """Cria pool síncrono com suporte a pgvector."""
    return ConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        configure=configure_sync_conn,
        open=True,
    )


def create_async_pool(
    database_url: str,
    min_size: int = 1,
    max_size: int = 10,
) -> AsyncConnectionPool[Any]:
    """Cria pool assíncrono para o FastAPI (sem abrir imediatamente no construtor)."""
    return AsyncConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        configure=configure_async_conn,
        open=False,
    )


def apply_migrations(database_url: str, migrations_dir: Path) -> list[str]:
    """Aplica arquivos .sql ordenados de migrations_dir de forma idempotente."""
    applied_now: list[str] = []
    sql_files = sorted(migrations_dir.glob("*.sql"))
    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                  filename   text PRIMARY KEY,
                  applied_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            cur.execute("SELECT filename FROM schema_migrations")
            already = {str(row[0]) for row in cur.fetchall()}

            for path in sql_files:
                if path.name in already:
                    continue
                sql_text = path.read_text(encoding="utf-8")
                cur.execute(trusted_sql(sql_text))
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
                applied_now.append(path.name)
        conn.commit()
    return applied_now
