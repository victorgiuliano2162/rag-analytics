"""Testes de integração: bcrypt, sessões HttpOnly, RBAC, Fernet, SSE e analytics."""

import hashlib
import os
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import httpx
import numpy as np
import psycopg
import pytest
from cryptography.fernet import Fernet
from numpy.typing import NDArray

from rag.api.app import create_app
from rag.auth.passwords import PasswordPolicyError, hash_password, verify_password
from rag.db import apply_migrations, connect_sync
from rag.embeddings import OllamaEmbedder
from rag.llm.base import GenMetrics
from rag.settings import Settings
from rag.store import ensure_project


class FakeDeterministicEmbedder(OllamaEmbedder):
    """Embedder rápido e determinístico de 1024 dimensões para testes de API."""

    def __init__(self) -> None:
        super().__init__(base_url="http://127.0.0.1:11434", model="fake", expected_dim=1024)

    def _vec_for(self, text: str) -> NDArray[np.float32]:
        seed = int.from_bytes(hashlib.sha256(text.lower().encode("utf-8")).digest()[:4], "little")
        rng = np.random.default_rng(seed)
        v = rng.standard_normal(1024).astype(np.float32)
        # Injeta sinal semântico compartilhado por palavras-chave de teste
        if "cliente" in text.lower() or "cadastro" in text.lower():
            v[0:32] += 8.0
        if "job" in text.lower() or "tabela" in text.lower() or "billing" in text.lower():
            v[32:64] += 8.0
        norm = float(np.linalg.norm(v))
        return (v / norm).astype(np.float32)

    def embed_texts(self, texts: Sequence[str]) -> list[NDArray[np.float32]]:
        return [self._vec_for(t) for t in texts]

    async def aembed_one(
        self,
        text: str,
        client: httpx.AsyncClient | None = None,
    ) -> NDArray[np.float32]:
        return self._vec_for(text)


class FakeStreamingLLM:
    """LLM falso para validar pipeline SSE, perfil de prompt recebido e citações."""

    name: str = "gemini"
    model: str = "fake-gemini"

    def __init__(self) -> None:
        self.metrics = GenMetrics(provider="gemini", model="fake-gemini", ttft_s=0.05, total_s=0.1)
        self.last_system: str = ""
        self.last_user: str = ""

    async def generate(self, system: str, user: str) -> AsyncIterator[str]:
        self.last_system = system
        self.last_user = user
        for tok in ["Acesse ", "Menu Cadastros > Clientes ", "[1]."]:
            yield tok


def test_bcrypt_password_policy() -> None:
    with pytest.raises(PasswordPolicyError):
        hash_password("curta123")
    with pytest.raises(PasswordPolicyError):
        hash_password("a" * 80)

    hashed = hash_password("SenhaForteValida123!")
    assert hashed.startswith("$2")
    assert verify_password("SenhaForteValida123!", hashed) is True
    assert verify_password("Errada12345!", hashed) is False


def _resolve_test_database_url(base_url: str) -> str:
    """Usa TEST_DATABASE_URL ou cria/aponta para um banco isolado 'rag_test'."""
    override = os.environ.get("TEST_DATABASE_URL", "").strip()
    if override:
        return override
    parsed = urlparse(base_url)
    test_url = urlunparse(parsed._replace(path="/rag_test"))
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    with psycopg.connect(admin_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = 'rag_test'")
            if cur.fetchone() is None:
                cur.execute("CREATE DATABASE rag_test")
    return test_url


@pytest.mark.asyncio
async def test_full_api_rbac_isolation_sse_secrets_and_analytics(tmp_path: Path) -> None:
    base_settings = Settings()
    test_db_url = _resolve_test_database_url(base_settings.database_url)
    apply_migrations(test_db_url, Path("./migrations"))

    fernet_key = Fernet.generate_key().decode("utf-8")
    corpus_dir = tmp_path / "corpus"
    build_dir = tmp_path / "build"
    (corpus_dir / "test-proj-a").mkdir(parents=True)
    (corpus_dir / "test-proj-b").mkdir(parents=True)

    test_settings = Settings(
        database_url=test_db_url,
        app_secret_key=fernet_key,
        corpus_dir=corpus_dir,
        build_dir=build_dir,
        min_cosine_sim=0.10,
    )

    embedder = FakeDeterministicEmbedder()
    fake_llm = FakeStreamingLLM()

    # Prepara projetos, chunks (public + internal) e admin inicial no Postgres isolado (rag_test)
    with connect_sync(test_settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM users
                WHERE email IN (
                  'admin.test@rag.local', 'sup.test@rag.local', 'cli.test@rag.local'
                )
                """
            )
            cur.execute("DELETE FROM projects WHERE slug IN ('test-proj-a', 'test-proj-b')")
            cur.execute("DELETE FROM app_secrets WHERE key = 'gemini_api_key'")
        proj_a = ensure_project(conn, slug="test-proj-a", name="Projeto Teste A")
        proj_b = ensure_project(conn, slug="test-proj-b", name="Projeto Teste B")

        with conn.cursor() as cur:
            # Admin inicial
            cur.execute(
                """
                INSERT INTO users (email, name, password_hash, role, is_active)
                VALUES ('admin.test@rag.local', 'Admin Teste', %s, 'admin', true)
                """,
                (hash_password("AdminSenha123!"),),
            )
            # Doc público no Projeto A
            cur.execute(
                """
                INSERT INTO documents (
                  project_id, doc_key, title, source_path,
                  source_type, visibility, content_hash
                )
                VALUES (
                  %s, 'manual-clientes', 'Manual de Clientes',
                  'md/clientes.md', 'md', 'public', 'h1'
                )
                RETURNING id
                """,
                (proj_a.id,),
            )
            doc_pub_row = cur.fetchone()
            assert doc_pub_row is not None
            doc_pub_id = int(doc_pub_row[0])

            # Doc interno no Projeto A
            cur.execute(
                """
                INSERT INTO documents (
                  project_id, doc_key, title, source_path,
                  source_type, visibility, content_hash
                )
                VALUES (
                  %s, 'jobs-internos', 'Jobs Internos',
                  'md/jobs.md', 'md', 'internal', 'h2'
                )
                RETURNING id
                """,
                (proj_a.id,),
            )
            doc_int_row = cur.fetchone()
            assert doc_int_row is not None
            doc_int_id = int(doc_int_row[0])

            # Doc público no Projeto B
            cur.execute(
                """
                INSERT INTO documents (
                  project_id, doc_key, title, source_path,
                  source_type, visibility, content_hash
                )
                VALUES (%s, 'manual-b', 'Manual B', 'md/b.md', 'md', 'public', 'h3')
                RETURNING id
                """,
                (proj_b.id,),
            )
            doc_b_row = cur.fetchone()
            assert doc_b_row is not None
            doc_b_id = int(doc_b_row[0])

            vec_cli = embedder.embed_one("cadastro de cliente no menu")
            vec_job = embedder.embed_one("job billing_sync tabela billing_invoices")

            cur.execute(
                """
                INSERT INTO chunks (
                  project_id, document_id, ordinal, doc_title,
                  heading_path, source_type, visibility, content, embedding
                )
                VALUES (
                  %s, %s, 0, 'Manual de Clientes', 'Cadastro > Novo', 'md', 'public',
                  'Para cadastrar cliente acesse Menu Cadastros > Clientes > Novo.', %s
                )
                RETURNING id
                """,
                (proj_a.id, doc_pub_id, vec_cli),
            )
            c_pub_row = cur.fetchone()
            assert c_pub_row is not None
            chunk_pub_id = int(c_pub_row[0])

            cur.execute(
                """
                INSERT INTO chunks (
                  project_id, document_id, ordinal, doc_title,
                  heading_path, source_type, visibility, content, embedding
                )
                VALUES (
                  %s, %s, 0, 'Jobs Internos', 'Rotinas', 'md', 'internal',
                  'O job billing_sync grava na tabela billing_invoices.', %s
                )
                RETURNING id
                """,
                (proj_a.id, doc_int_id, vec_job),
            )
            c_int_row = cur.fetchone()
            assert c_int_row is not None
            chunk_int_id = int(c_int_row[0])

            cur.execute(
                """
                INSERT INTO chunks (
                  project_id, document_id, ordinal, doc_title,
                  heading_path, source_type, visibility, content, embedding
                )
                VALUES (
                  %s, %s, 0, 'Manual B', 'Geral', 'md', 'public',
                  'Conteúdo exclusivo do projeto B.', %s
                )
                RETURNING id
                """,
                (proj_b.id, doc_b_id, vec_cli),
            )
            c_b_row = cur.fetchone()
            assert c_b_row is not None
            chunk_b_id = int(c_b_row[0])
        conn.commit()

    app = create_app(test_settings, llm_override=fake_llm, embedder_override=embedder)
    csrf = {"X-Requested-With": "fetch"}

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as admin_client,
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as sup_client,
            httpx.AsyncClient(transport=transport, base_url="http://testserver") as cli_client,
        ):
            # 1. Login como Admin (cookie HttpOnly)
            r_login = await admin_client.post(
                "/api/auth/login",
                json={"email": "admin.test@rag.local", "password": "AdminSenha123!"},
            )
            assert r_login.status_code == 200
            assert "rag_session" in admin_client.cookies

            # 2. Admin rotaciona chave Gemini -> salva criptografada e mascarada
            raw_gemini_key = "AIzaSyTestFakeSecretKey9876"
            r_rot = await admin_client.put(
                "/api/admin/settings/gemini",
                headers=csrf,
                json={
                    "api_key": raw_gemini_key,
                    "model": "gemini-2.5-flash",
                    "validate_before_save": False,
                },
            )
            assert r_rot.status_code == 200
            rot_data = r_rot.json()
            assert rot_data["key_hint"] == "...9876"
            assert raw_gemini_key not in r_rot.text

            # Verifica que no banco o valor está criptografado (ilegível em claro)
            with (
                psycopg.connect(test_settings.database_url) as check_conn,
                check_conn.cursor() as cur,
            ):
                cur.execute("SELECT encrypted_value FROM app_secrets WHERE key = 'gemini_api_key'")
                enc_row = cur.fetchone()
                assert enc_row is not None
                assert raw_gemini_key.encode("utf-8") not in bytes(enc_row[0])

            # 3. Admin configura origem S3 criptografada no Projeto B
            r_src = await admin_client.put(
                "/api/projects/test-proj-b/source",
                headers=csrf,
                json={
                    "source_kind": "s3",
                    "source_config": {"bucket": "corp-docs", "prefix": "proj-b/"},
                    "credentials": {
                        "access_key_id": "AKIATESTKEY12345",
                        "secret_access_key": "SuperSecretS3KeyValue",
                    },
                },
            )
            assert r_src.status_code == 200
            assert r_src.json()["credentials_hint"] == "AKIA...2345"
            assert "SuperSecretS3KeyValue" not in r_src.text

            # 4. Admin cria usuário Suporte
            r_create_sup = await admin_client.post(
                "/api/users",
                headers=csrf,
                json={
                    "email": "sup.test@rag.local",
                    "name": "Suporte Teste",
                    "password": "SuporteSenha123!",
                    "role": "suporte",
                },
            )
            assert r_create_sup.status_code == 201

            # 5. Suporte cria Cliente em test-proj-a, mas é bloqueado em Admin/chave/delete
            assert (
                await sup_client.post(
                    "/api/auth/login",
                    json={"email": "sup.test@rag.local", "password": "SuporteSenha123!"},
                )
            ).status_code == 200

            r_sup_forbid_admin = await sup_client.post(
                "/api/users",
                headers=csrf,
                json={
                    "email": "evil@rag.local",
                    "name": "Evil",
                    "password": "EvilPassword123!",
                    "role": "admin",
                },
            )
            assert r_sup_forbid_admin.status_code == 403

            r_sup_forbid_key = await sup_client.get("/api/admin/settings/gemini")
            assert r_sup_forbid_key.status_code == 403

            r_sup_forbid_del = await sup_client.delete(
                "/api/projects/test-proj-b",
                headers=csrf,
            )
            assert r_sup_forbid_del.status_code == 403

            r_create_cli = await sup_client.post(
                "/api/users",
                headers=csrf,
                json={
                    "email": "cli.test@rag.local",
                    "name": "Cliente Teste",
                    "password": "ClienteSenha123!",
                    "role": "cliente",
                    "project_slugs": ["test-proj-a"],
                },
            )
            assert r_create_cli.status_code == 201

            # 6. Login como Cliente: isolamento estrito de projeto, visibilidade e prompt
            r_cli_me = await cli_client.post(
                "/api/auth/login",
                json={"email": "cli.test@rag.local", "password": "ClienteSenha123!"},
            )
            assert r_cli_me.status_code == 200
            cli_projects = [p["slug"] for p in r_cli_me.json()["projects"]]
            assert cli_projects == ["test-proj-a"]

            # Cliente bloqueado no Projeto B, chunk interno, chunk de outro projeto e analytics
            assert (
                await cli_client.post(
                    "/api/chat",
                    headers=csrf,
                    json={"project_slug": "test-proj-b", "question": "Como funciona?"},
                )
            ).status_code == 403
            assert (await cli_client.get(f"/api/chunks/{chunk_pub_id}")).status_code == 200
            assert (await cli_client.get(f"/api/chunks/{chunk_int_id}")).status_code == 403
            assert (await cli_client.get(f"/api/chunks/{chunk_b_id}")).status_code == 403
            assert (await cli_client.get("/api/analytics/overview")).status_code == 403

            # Cliente tenta pedir suporte, mas backend força cliente e oculta internal
            r_chat_cli = await cli_client.post(
                "/api/chat",
                headers=csrf,
                json={
                    "project_slug": "test-proj-a",
                    "question": "Como fazer cadastro de cliente e qual tabela billing grava?",
                    "prompt_profile": "suporte",
                },
            )
            assert r_chat_cli.status_code == 200
            assert "event: sources" in r_chat_cli.text
            assert "event: done" in r_chat_cli.text
            assert "billing_invoices" not in fake_llm.last_user
            assert "NÃO mencione detalhes internos" in fake_llm.last_system

            # Extrai query_id do evento done e envia feedback positivo
            done_line = [
                ln
                for ln in r_chat_cli.text.splitlines()
                if ln.startswith("data: ") and '"query_id"' in ln
            ][-1]
            import json as _json

            done_obj = _json.loads(done_line[6:])
            assert done_obj["profile"] == "cliente"
            qid = int(done_obj["query_id"])

            r_fb = await cli_client.post(
                "/api/feedback",
                headers=csrf,
                json={"query_id": qid, "feedback": 1},
            )
            assert r_fb.status_code == 200

            # 7. Suporte consulta Chat técnico (vê internal) e acessa Analytics
            r_chat_sup = await sup_client.post(
                "/api/chat",
                headers=csrf,
                json={
                    "project_slug": "test-proj-a",
                    "question": "Qual job e tabela billing grava?",
                },
            )
            assert r_chat_sup.status_code == 200
            assert "billing_invoices" in fake_llm.last_user
            assert "nomes de jobs/rotinas" in fake_llm.last_system

            r_ov = await sup_client.get("/api/analytics/overview?projects=test-proj-a")
            assert r_ov.status_code == 200
            assert r_ov.json()["total_queries"] >= 2

            r_wc = await sup_client.get("/api/analytics/wordcloud?projects=test-proj-a")
            assert r_wc.status_code == 200
            terms = [w["term"] for w in r_wc.json()["words"]]
            assert "cadastro" in terms or "billing" in terms

            r_seg = await sup_client.get("/api/analytics/question-segments?projects=test-proj-a")
            assert r_seg.status_code == 200
            assert len(r_seg.json()["segments"]) >= 1

    # Limpeza dos dados de teste (e restauração do segredo Gemini original, se existia)
    with connect_sync(test_settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM users
                WHERE email IN (
                  'admin.test@rag.local', 'sup.test@rag.local', 'cli.test@rag.local'
                )
                """
            )
            cur.execute("DELETE FROM projects WHERE slug IN ('test-proj-a', 'test-proj-b')")
            cur.execute(
                "DELETE FROM app_secrets WHERE key IN ('gemini_api_key', %s, %s)",
                (f"project:{proj_a.id}:source_credentials", f"project:{proj_b.id}:source_credentials"),
            )
        conn.commit()
