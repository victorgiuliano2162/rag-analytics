"""Criptografia simétrica autenticada (Fernet) para chaves Gemini e credenciais de nuvem."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import psycopg
from cryptography.fernet import Fernet, InvalidToken

from rag._typing import as_str_dict
from rag.auth.rbac import AuthenticatedUser, PermissionDeniedError, can_rotate_secrets
from rag.ingest.sources import LocalSource, SourceKind

GEMINI_SECRET_KEY = "gemini_api_key"


def make_fernet(app_secret_key: str) -> Fernet:
    """Cria instância Fernet a partir de APP_SECRET_KEY."""
    if not app_secret_key:
        raise RuntimeError("APP_SECRET_KEY não configurada.")
    return Fernet(app_secret_key.encode("utf-8"))


def mask_key_hint(raw: str) -> str:
    """Gera representação mascarada segura (ex.: ...x9K2), jamais expondo o segredo completo."""
    cleaned = raw.strip()
    if len(cleaned) <= 4:
        return "****"
    return f"...{cleaned[-4:]}"


def mask_cloud_credentials_hint(kind: SourceKind, credentials: dict[str, Any]) -> str:
    """Gera resumo mascarado para credenciais S3 ou GCS."""
    if kind == "s3":
        ak = str(credentials.get("access_key_id", "")).strip()
        if len(ak) >= 8:
            return f"{ak[:4]}...{ak[-4:]}"
        return mask_key_hint(ak)
    if kind == "gcs":
        try:
            sa = json.loads(str(credentials.get("service_account_json", "{}")))
            email = str(sa.get("client_email", ""))
            if "@" in email:
                local, domain = email.split("@", 1)
                prefix = local[:3] if len(local) >= 3 else local
                return f"{prefix}***@{domain}"
        except Exception:
            pass
        return "service-account-configured"
    return ""


@dataclass(slots=True)
class GeminiStatus:
    """Status seguro (mascarado) da configuração da API do Gemini."""

    configured: bool
    source: Literal["db", "env", "none"]
    key_hint: str
    model: str
    updated_at: datetime | None = None
    updated_by_email: str | None = None


@dataclass(slots=True)
class ProjectSourceStatus:
    """Configuração de origem de documentos de um projeto sem expor segredos."""

    project_slug: str
    source_kind: SourceKind
    source_config: dict[str, Any]
    credentials_configured: bool
    credentials_hint: str
    updated_at: datetime | None = None
    updated_by_email: str | None = None


def get_gemini_credentials_sync(
    conn: psycopg.Connection[Any],
    *,
    app_secret_key: str,
    env_api_key: str,
    env_model: str,
) -> tuple[str, str, Literal["db", "env", "none"]]:
    """Lê chave Gemini ativa do banco (descriptografando com Fernet) ou faz fallback para .env."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT encrypted_value, metadata FROM app_secrets WHERE key = %s",
            (GEMINI_SECRET_KEY,),
        )
        row = cur.fetchone()
    if row is not None and app_secret_key:
        try:
            fernet = make_fernet(app_secret_key)
            raw_bytes = bytes(row[0])
            api_key = fernet.decrypt(raw_bytes).decode("utf-8")
            meta = as_str_dict(row[1])
            model = str(meta.get("model") or env_model)
            return (api_key, model, "db")
        except InvalidToken:
            pass
    if env_api_key.strip():
        return (env_api_key.strip(), env_model, "env")
    return ("", env_model, "none")


async def get_gemini_credentials_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    app_secret_key: str,
    env_api_key: str,
    env_model: str,
) -> tuple[str, str, Literal["db", "env", "none"]]:
    """Versão assíncrona para inicialização da API."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT encrypted_value, metadata FROM app_secrets WHERE key = %s",
            (GEMINI_SECRET_KEY,),
        )
        row = await cur.fetchone()
    if row is not None and app_secret_key:
        try:
            fernet = make_fernet(app_secret_key)
            raw_bytes = bytes(row[0])
            api_key = fernet.decrypt(raw_bytes).decode("utf-8")
            meta = as_str_dict(row[1])
            model = str(meta.get("model") or env_model)
            return (api_key, model, "db")
        except InvalidToken:
            pass
    if env_api_key.strip():
        return (env_api_key.strip(), env_model, "env")
    return ("", env_model, "none")


async def get_gemini_status_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    env_api_key: str,
    env_model: str,
) -> GeminiStatus:
    """Retorna status mascarado da chave Gemini (nunca descriptografa nem retorna a chave)."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT s.key_hint, s.metadata, s.updated_at, u.email
            FROM app_secrets s
            LEFT JOIN users u ON u.id = s.updated_by
            WHERE s.key = %s
            """,
            (GEMINI_SECRET_KEY,),
        )
        row = await cur.fetchone()
    if row is not None:
        meta = as_str_dict(row[1])
        return GeminiStatus(
            configured=True,
            source="db",
            key_hint=str(row[0]),
            model=str(meta.get("model") or env_model),
            updated_at=row[2],
            updated_by_email=str(row[3]) if row[3] is not None else None,
        )
    if env_api_key.strip():
        return GeminiStatus(
            configured=True,
            source="env",
            key_hint=mask_key_hint(env_api_key),
            model=env_model,
        )
    return GeminiStatus(
        configured=False,
        source="none",
        key_hint="",
        model=env_model,
    )


async def rotate_gemini_key_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    actor: AuthenticatedUser,
    app_secret_key: str,
    new_api_key: str,
    model: str,
) -> GeminiStatus:
    """Criptografa nova chave Gemini com Fernet, persiste em app_secrets e grava auditoria."""
    if not can_rotate_secrets(actor.role):
        raise PermissionDeniedError("Apenas administradores podem rotacionar a chave do Gemini.")
    clean_key = new_api_key.strip()
    if not clean_key:
        raise ValueError("A nova chave de API não pode ser vazia.")
    clean_model = model.strip()
    if not clean_model:
        raise ValueError("O modelo do Gemini é obrigatório.")

    fernet = make_fernet(app_secret_key)
    encrypted = fernet.encrypt(clean_key.encode("utf-8"))
    hint = mask_key_hint(clean_key)
    meta_json = json.dumps({"model": clean_model})

    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO app_secrets (
              key, encrypted_value, key_hint, metadata, updated_by, updated_at
            )
            VALUES (%s, %s, %s, %s::jsonb, %s, now())
            ON CONFLICT (key) DO UPDATE
              SET encrypted_value = EXCLUDED.encrypted_value,
                  key_hint = EXCLUDED.key_hint,
                  metadata = EXCLUDED.metadata,
                  updated_by = EXCLUDED.updated_by,
                  updated_at = now()
            RETURNING updated_at
            """,
            (GEMINI_SECRET_KEY, encrypted, hint, meta_json, actor.id),
        )
        row = await cur.fetchone()
        updated_at = row[0] if row else None
        await cur.execute(
            """
            INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
            VALUES (%s, 'secret.rotate', 'secret', %s, %s::jsonb)
            """,
            (
                actor.id,
                GEMINI_SECRET_KEY,
                json.dumps({"key_hint": hint, "model": clean_model}),
            ),
        )
    await conn.commit()
    return GeminiStatus(
        configured=True,
        source="db",
        key_hint=hint,
        model=clean_model,
        updated_at=updated_at,
        updated_by_email=actor.email,
    )


def _project_secret_key(project_id: int) -> str:
    return f"project:{project_id}:source_credentials"


async def get_project_source_status_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    project_id: int,
    project_slug: str,
) -> ProjectSourceStatus:
    """Retorna configuração de origem do projeto com credenciais mascaradas."""
    secret_key = _project_secret_key(project_id)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT ps.source_kind, ps.source_config, ps.updated_at, u.email, s.key_hint
            FROM project_sources ps
            LEFT JOIN users u ON u.id = ps.updated_by
            LEFT JOIN app_secrets s ON s.key = %s
            WHERE ps.project_id = %s
            """,
            (secret_key, project_id),
        )
        row = await cur.fetchone()
    if row is None:
        return ProjectSourceStatus(
            project_slug=project_slug,
            source_kind="local",
            source_config={"path": project_slug},
            credentials_configured=False,
            credentials_hint="",
        )
    kind_str = str(row[0])
    kind: SourceKind = "s3" if kind_str == "s3" else ("gcs" if kind_str == "gcs" else "local")
    cfg = as_str_dict(row[1])
    hint = str(row[4]) if row[4] is not None else ""
    return ProjectSourceStatus(
        project_slug=project_slug,
        source_kind=kind,
        source_config=cfg,
        credentials_configured=bool(hint),
        credentials_hint=hint,
        updated_at=row[2],
        updated_by_email=str(row[3]) if row[3] is not None else None,
    )


async def update_project_source_async(
    conn: psycopg.AsyncConnection[Any],
    *,
    actor: AuthenticatedUser,
    app_secret_key: str,
    corpus_root: Path,
    project_id: int,
    project_slug: str,
    source_kind: SourceKind,
    source_config: dict[str, Any],
    credentials: dict[str, Any] | None = None,
) -> ProjectSourceStatus:
    """Atualiza origem de documentos (local/s3/gcs), criptografando credenciais com Fernet."""
    if not can_rotate_secrets(actor.role):
        raise PermissionDeniedError(
            "Apenas administradores podem alterar a origem e credenciais de documentos."
        )

    secret_key = _project_secret_key(project_id)
    clean_cfg: dict[str, Any] = {}
    hint = ""

    if source_kind == "local":
        rel_path = str(source_config.get("path") or project_slug).strip()
        # Valida contra path traversal antes de persistir
        LocalSource(corpus_root=corpus_root, rel_path=rel_path)
        clean_cfg = {"path": rel_path}
    elif source_kind == "s3":
        clean_cfg = {
            "bucket": str(source_config.get("bucket", "")).strip(),
            "prefix": str(source_config.get("prefix", "")).strip().lstrip("/"),
            "region": str(source_config.get("region", "us-east-1")).strip() or "us-east-1",
            "endpoint_url": str(source_config.get("endpoint_url", "")).strip(),
        }
        if not clean_cfg["bucket"]:
            raise ValueError("Bucket S3 é obrigatório.")
    elif source_kind == "gcs":
        clean_cfg = {
            "bucket": str(source_config.get("bucket", "")).strip(),
            "prefix": str(source_config.get("prefix", "")).strip().lstrip("/"),
        }
        if not clean_cfg["bucket"]:
            raise ValueError("Bucket GCS é obrigatório.")

    async with conn.cursor() as cur:
        if source_kind == "local":
            await cur.execute("DELETE FROM app_secrets WHERE key = %s", (secret_key,))
        elif credentials:
            fernet = make_fernet(app_secret_key)
            cred_json = json.dumps(credentials)
            encrypted = fernet.encrypt(cred_json.encode("utf-8"))
            hint = mask_cloud_credentials_hint(source_kind, credentials)
            await cur.execute(
                """
                INSERT INTO app_secrets (
                  key, encrypted_value, key_hint, metadata, updated_by, updated_at
                )
                VALUES (%s, %s, %s, %s::jsonb, %s, now())
                ON CONFLICT (key) DO UPDATE
                  SET encrypted_value = EXCLUDED.encrypted_value,
                      key_hint = EXCLUDED.key_hint,
                      metadata = EXCLUDED.metadata,
                      updated_by = EXCLUDED.updated_by,
                      updated_at = now()
                """,
                (secret_key, encrypted, hint, json.dumps({"kind": source_kind}), actor.id),
            )
        else:
            await cur.execute("SELECT key_hint FROM app_secrets WHERE key = %s", (secret_key,))
            existing_secret = await cur.fetchone()
            if existing_secret is None:
                raise ValueError("Credenciais de nuvem são obrigatórias na primeira configuração.")
            hint = str(existing_secret[0])

        await cur.execute(
            """
            INSERT INTO project_sources (
              project_id, source_kind, source_config, updated_by, updated_at
            )
            VALUES (%s, %s, %s::jsonb, %s, now())
            ON CONFLICT (project_id) DO UPDATE
              SET source_kind = EXCLUDED.source_kind,
                  source_config = EXCLUDED.source_config,
                  updated_by = EXCLUDED.updated_by,
                  updated_at = now()
            RETURNING updated_at
            """,
            (project_id, source_kind, json.dumps(clean_cfg), actor.id),
        )
        row = await cur.fetchone()
        updated_at = row[0] if row else None

        await cur.execute(
            """
            INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
            VALUES (%s, 'project_source.update', 'project', %s, %s::jsonb)
            """,
            (
                actor.id,
                project_slug,
                json.dumps(
                    {
                        "source_kind": source_kind,
                        "source_config": clean_cfg,
                        "credentials_hint": hint,
                    }
                ),
            ),
        )
    await conn.commit()
    return ProjectSourceStatus(
        project_slug=project_slug,
        source_kind=source_kind,
        source_config=clean_cfg,
        credentials_configured=bool(hint),
        credentials_hint=hint,
        updated_at=updated_at,
        updated_by_email=actor.email,
    )


def load_project_source_credentials_sync(
    conn: psycopg.Connection[Any],
    *,
    app_secret_key: str,
    project_id: int,
    project_slug: str,
) -> tuple[SourceKind, dict[str, Any], dict[str, Any] | None]:
    """Carrega configuração e segredo descriptografado do projeto para ingestão."""
    secret_key = _project_secret_key(project_id)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT source_kind, source_config FROM project_sources WHERE project_id = %s",
            (project_id,),
        )
        row = cur.fetchone()
        if row is None:
            return ("local", {"path": project_slug}, None)
        kind_str = str(row[0])
        kind: SourceKind = "s3" if kind_str == "s3" else ("gcs" if kind_str == "gcs" else "local")
        cfg = as_str_dict(row[1])
        if kind == "local":
            return ("local", cfg, None)
        cur.execute("SELECT encrypted_value FROM app_secrets WHERE key = %s", (secret_key,))
        s_row = cur.fetchone()
    if s_row is None:
        return (kind, cfg, None)
    fernet = make_fernet(app_secret_key)
    decrypted = fernet.decrypt(bytes(s_row[0])).decode("utf-8")
    creds: dict[str, Any] = json.loads(decrypted)
    return (kind, cfg, creds)
