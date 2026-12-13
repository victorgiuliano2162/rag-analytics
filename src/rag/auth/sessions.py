"""Sessões server-side no PostgreSQL (token opaco + sha256) e proteção contra força bruta."""

import hashlib
import secrets
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from rag.auth.rbac import AuthenticatedUser, parse_role


def hash_session_token(raw_token: str) -> str:
    """Calcula o SHA-256 hexadecimal do token de sessão (nunca salvar o token puro no banco)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def create_session_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    user_id: int,
    ttl_hours: int = 24,
    user_agent: str = "",
    ip_address: str = "",
) -> tuple[str, datetime]:
    """Cria sessão no banco e devolve (token_opaco_para_cookie, expires_at)."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    expires_at = datetime.now(UTC) + timedelta(hours=ttl_hours)
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM sessions WHERE expires_at < now()")
        await cur.execute(
            """
            INSERT INTO sessions (token_hash, user_id, expires_at, user_agent, ip_address)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (token_hash, user_id, expires_at, user_agent[:500], ip_address[:100]),
        )
        await cur.execute(
            "UPDATE users SET last_login_at = now() WHERE id = %s",
            (user_id,),
        )
    await conn.commit()
    return (raw_token, expires_at)


async def get_session_user_async(
    conn: psycopg.AsyncConnection[Any],
    raw_token: str,
) -> AuthenticatedUser | None:
    """Valida token de sessão ativo e retorna o usuário se estiver ativo."""
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT u.id, u.email, u.name, u.role, u.is_active
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = %s
              AND s.expires_at > now()
              AND u.is_active = true
            """,
            (token_hash,),
        )
        row = await cur.fetchone()
        if row is None:
            return None
        await cur.execute(
            "UPDATE sessions SET last_seen_at = now() WHERE token_hash = %s",
            (token_hash,),
        )
    await conn.commit()
    return AuthenticatedUser(
        id=int(row[0]),
        email=str(row[1]),
        name=str(row[2]),
        role=parse_role(str(row[3])),
        is_active=bool(row[4]),
    )


async def delete_session_async(conn: psycopg.AsyncConnection[Any], raw_token: str) -> None:
    """Encerra a sessão correspondente ao cookie atual (logout)."""
    if not raw_token:
        return
    token_hash = hash_session_token(raw_token)
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))
    await conn.commit()


async def revoke_user_sessions_async(conn: psycopg.AsyncConnection[Any], user_id: int) -> None:
    """Revoga imediatamente todas as sessões de um usuário (troca de senha, role ou desativação)."""
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))


def revoke_user_sessions_sync(conn: psycopg.Connection[Any], user_id: int) -> None:
    """Versão síncrona para comandos de CLI (reset-password)."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))


class LoginRateLimiter:
    """Limitador simples em memória contra tentativas de força bruta por (ip, email)."""

    def __init__(self, max_failures: int = 5, window_seconds: float = 900.0) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._attempts.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def is_blocked(self, ip: str, email: str) -> bool:
        """Indica se o par (ip, email) excedeu o número máximo de falhas na janela."""
        now = time.monotonic()
        q = self._prune(f"{ip}|{email}", now)
        return len(q) >= self.max_failures

    def record_failure(self, ip: str, email: str) -> None:
        """Registra uma falha de login."""
        now = time.monotonic()
        q = self._prune(f"{ip}|{email}", now)
        q.append(now)

    def reset(self, ip: str, email: str) -> None:
        """Limpa contador após login bem-sucedido."""
        self._attempts.pop(f"{ip}|{email}", None)
