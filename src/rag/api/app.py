"""Aplicação FastAPI principal: autenticação, chat SSE, gestão RBAC e analytics."""

import asyncio
import json
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import httpx
import numpy as np
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from numpy.typing import NDArray
from psycopg_pool import AsyncConnectionPool

from rag._typing import as_obj_list, as_str_dict, trusted_sql
from rag.analytics.clustering import SegmentSort
from rag.analytics.keywords import extract_keywords
from rag.analytics.queries import (
    AnalyticsFilters,
    AnswerStatusFilter,
    FeedbackFilter,
    Granularity,
    export_eval_yaml_async,
    fetch_overview_async,
    fetch_queries_page_async,
    fetch_question_segments_async,
    fetch_timeseries_async,
    fetch_top_documents_async,
    fetch_wordcloud_async,
)
from rag.answer import (
    format_sources,
    make_short_circuit_answer,
    postprocess_answer,
)
from rag.api.schemas import (
    AuditLogOut,
    ChangePasswordRequest,
    ChatRequest,
    ChunkDetailOut,
    ConnectionTestOut,
    DocumentOut,
    FeedbackRequest,
    GeminiKeyRotateRequest,
    GeminiKeyTestRequest,
    GeminiModelItem,
    GeminiModelsOut,
    GeminiModelsRequest,
    GeminiSettingsOut,
    LoginRequest,
    ProjectCreateRequest,
    ProjectOut,
    ProjectSourceOut,
    ProjectSourceUpdateRequest,
    ProjectUpdateRequest,
    ReindexStatusOut,
    UserCreateRequest,
    UserMeOut,
    UserOut,
    UserUpdateRequest,
)
from rag.auth.passwords import (
    PasswordPolicyError,
    hash_password,
    normalize_email,
    verify_dummy_password,
    verify_password,
)
from rag.auth.rbac import (
    AuthenticatedUser,
    PermissionDeniedError,
    can_access_all_projects,
    can_access_analytics,
    can_delete_projects,
    can_manage_projects,
    can_manage_user,
    can_rotate_secrets,
    parse_role,
    resolve_rag_context,
)
from rag.auth.secrets import (
    get_gemini_credentials_async,
    get_gemini_status_async,
    get_project_source_status_async,
    load_project_source_credentials_sync,
    rotate_gemini_key_async,
    update_project_source_async,
)
from rag.auth.sessions import (
    LoginRateLimiter,
    create_session_async,
    delete_session_async,
    get_session_user_async,
    revoke_user_sessions_async,
)
from rag.db import connect_sync, create_async_pool
from rag.embeddings import EmbeddingError, OllamaEmbedder
from rag.ingest.pipeline import ingest_project
from rag.ingest.sources import SourceSecurityError, build_corpus_source
from rag.llm.base import LLM, LLMError
from rag.llm.factory import build_llm_providers
from rag.llm.gemini import GeminiLLM, list_gemini_models, validate_gemini_api_key
from rag.llm.ollama import OllamaLLM
from rag.prompt import (
    ABSTENTION_PHRASE,
    ConversationTurn,
    build_prompt,
    contextualize_search_query,
    extract_comparison_terms,
    merge_retrieved_chunks,
)
from rag.settings import Settings, get_settings
from rag.store import (
    ProjectRecord,
    SearchFilters,
    default_rrf_weights,
    search_hybrid_async,
    should_short_circuit,
)


def _empty_reindex_jobs() -> dict[str, "ReindexJobState"]:
    return {}


def _empty_reindex_locks() -> dict[str, asyncio.Lock]:
    return {}


@dataclass(slots=True)
class ReindexJobState:
    """Estado em memória de reindexação em segundo plano por projeto."""

    project_slug: str
    status: Literal["idle", "running", "completed", "failed"] = "idle"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    ingested_docs: int = 0
    total_chunks: int = 0
    error: str | None = None


@dataclass(slots=True)
class AppState:
    """Dependências compartilhadas no lifespan da aplicação FastAPI."""

    settings: Settings
    pool: AsyncConnectionPool[Any]
    embedder: OllamaEmbedder
    http_client: httpx.AsyncClient
    llm: LLM
    gemini_llm: GeminiLLM
    ollama_llm: OllamaLLM
    login_limiter: LoginRateLimiter = field(default_factory=LoginRateLimiter)
    reindex_jobs: dict[str, ReindexJobState] = field(default_factory=_empty_reindex_jobs)
    reindex_locks: dict[str, asyncio.Lock] = field(default_factory=_empty_reindex_locks)


def _sse_event(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def create_app(
    custom_settings: Settings | None = None,
    *,
    llm_override: LLM | None = None,
    embedder_override: OllamaEmbedder | None = None,
) -> FastAPI:
    """Cria e configura a aplicação FastAPI com injeção limpa para produção e testes."""
    settings = custom_settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        pool = create_async_pool(settings.database_url)
        await pool.open()
        http_client = httpx.AsyncClient(timeout=120.0)
        embedder = embedder_override or OllamaEmbedder(
            base_url=settings.ollama_url,
            model=settings.embed_model,
            expected_dim=settings.embed_dim,
        )
        async with pool.connection() as conn:
            g_key, g_model, _ = await get_gemini_credentials_async(
                conn,
                app_secret_key=settings.app_secret_key,
                env_api_key=settings.gemini_api_key,
                env_model=settings.gemini_model,
            )
        default_llm, gemini_llm, ollama_llm = build_llm_providers(
            settings,
            active_gemini_key=g_key,
            active_gemini_model=g_model,
        )
        app.state.container = AppState(
            settings=settings,
            pool=pool,
            embedder=embedder,
            http_client=http_client,
            llm=llm_override or default_llm,
            gemini_llm=gemini_llm,
            ollama_llm=ollama_llm,
        )
        try:
            yield
        finally:
            await http_client.aclose()
            await pool.close()

    app = FastAPI(
        title="RAG Analytics API",
        version="2.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Requested-With"],
    )

    def get_state(request: Request) -> AppState:
        container: AppState = request.app.state.container
        return container

    def verify_csrf(request: Request, state: Annotated[AppState, Depends(get_state)]) -> None:
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        xrw = request.headers.get("X-Requested-With", "")
        origin = request.headers.get("Origin", "")
        allowed_origins = set(state.settings.cors_origin_list())
        if xrw.lower() == "fetch":
            return
        if origin and origin in allowed_origins:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Falha na verificação CSRF (envie cabeçalho X-Requested-With: fetch).",
        )

    async def get_current_user(
        request: Request,
        state: Annotated[AppState, Depends(get_state)],
    ) -> AuthenticatedUser:
        token = request.cookies.get(state.settings.cookie_name, "")
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sessão ausente ou expirada.",
            )
        async with state.pool.connection() as conn:
            user = await get_session_user_async(conn, token)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sessão inválida ou expirada.",
            )
        return user

    async def _list_authorized_projects(
        conn: psycopg.AsyncConnection[Any],
        user: AuthenticatedUser,
    ) -> list[ProjectOut]:
        async with conn.cursor() as cur:
            if can_access_all_projects(user.role):
                await cur.execute(
                    """
                    SELECT p.id, p.slug, p.name, p.description, p.is_active,
                           COALESCE(ps.source_kind, 'local') AS source_kind,
                           COUNT(d.id) FILTER (WHERE d.visibility = 'public') AS pub_cnt,
                           COUNT(d.id) FILTER (WHERE d.visibility = 'internal') AS int_cnt,
                           MAX(d.ingested_at) AS last_ingested
                    FROM projects p
                    LEFT JOIN project_sources ps ON ps.project_id = p.id
                    LEFT JOIN documents d ON d.project_id = p.id AND d.is_active = true
                    GROUP BY p.id, ps.source_kind
                    ORDER BY p.name ASC
                    """
                )
            else:
                await cur.execute(
                    """
                    SELECT p.id, p.slug, p.name, p.description, p.is_active,
                           'local' AS source_kind,
                           COUNT(d.id) FILTER (WHERE d.visibility = 'public') AS pub_cnt,
                           0 AS int_cnt,
                           MAX(d.ingested_at) AS last_ingested
                    FROM projects p
                    JOIN user_projects up ON up.project_id = p.id AND up.user_id = %s
                    LEFT JOIN documents d ON d.project_id = p.id AND d.is_active = true AND d.visibility = 'public'
                    WHERE p.is_active = true
                    GROUP BY p.id
                    ORDER BY p.name ASC
                    """,
                    (user.id,),
                )
            rows = await cur.fetchall()
        out: list[ProjectOut] = []
        for r in rows:
            sk_str = str(r[5])
            sk: Literal["local", "s3", "gcs"] = (
                "s3" if sk_str == "s3" else ("gcs" if sk_str == "gcs" else "local")
            )
            out.append(
                ProjectOut(
                    id=int(r[0]),
                    slug=str(r[1]),
                    name=str(r[2]),
                    description=str(r[3]),
                    is_active=bool(r[4]),
                    source_kind=sk,
                    public_docs_count=int(r[6] or 0),
                    internal_docs_count=int(r[7] or 0),
                    last_ingested_at=r[8],
                )
            )
        return out

    async def _resolve_authorized_project(
        conn: psycopg.AsyncConnection[Any],
        user: AuthenticatedUser,
        slug: str,
    ) -> ProjectRecord:
        async with conn.cursor() as cur:
            if can_access_all_projects(user.role):
                await cur.execute(
                    "SELECT id, slug, name, description, is_active FROM projects WHERE slug = %s",
                    (slug,),
                )
            else:
                await cur.execute(
                    """
                    SELECT p.id, p.slug, p.name, p.description, p.is_active
                    FROM projects p
                    JOIN user_projects up ON up.project_id = p.id
                    WHERE p.slug = %s AND up.user_id = %s AND p.is_active = true
                    """,
                    (slug, user.id),
                )
            row = await cur.fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado ao projeto solicitado ou projeto inexistente.",
            )
        return ProjectRecord(
            id=int(row[0]),
            slug=str(row[1]),
            name=str(row[2]),
            description=str(row[3]),
            is_active=bool(row[4]),
        )

    # -------------------------
    # Autenticação
    # -------------------------
    @app.post("/api/auth/login", response_model=UserMeOut)
    async def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
        state: Annotated[AppState, Depends(get_state)],
    ) -> UserMeOut:
        ip = request.client.host if request.client else "unknown"
        try:
            email = normalize_email(payload.email)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if state.login_limiter.is_blocked(ip, email):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Muitas tentativas de login falhas. Aguarde alguns minutos.",
            )

        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, email, name, password_hash, role, is_active
                    FROM users
                    WHERE email = %s
                    """,
                    (email,),
                )
                row = await cur.fetchone()

            if row is None:
                verify_dummy_password(payload.password)
                state.login_limiter.record_failure(ip, email)
                raise HTTPException(status_code=401, detail="E-mail ou senha inválidos.")

            if not bool(row[5]) or not verify_password(payload.password, str(row[3])):
                state.login_limiter.record_failure(ip, email)
                raise HTTPException(status_code=401, detail="E-mail ou senha inválidos.")

            state.login_limiter.reset(ip, email)
            user = AuthenticatedUser(
                id=int(row[0]),
                email=str(row[1]),
                name=str(row[2]),
                role=parse_role(str(row[4])),
                is_active=True,
            )
            ua = request.headers.get("user-agent", "")
            raw_token, _ = await create_session_async(
                conn,
                user_id=user.id,
                ttl_hours=state.settings.session_ttl_hours,
                user_agent=ua,
                ip_address=ip,
            )
            projects = await _list_authorized_projects(conn, user)

        response.set_cookie(
            key=state.settings.cookie_name,
            value=raw_token,
            httponly=True,
            secure=state.settings.cookie_secure,
            samesite="lax",
            path="/api",
            max_age=state.settings.session_ttl_hours * 3600,
        )
        return UserMeOut(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            projects=projects,
        )

    @app.post("/api/auth/logout", dependencies=[Depends(verify_csrf)])
    async def logout(
        request: Request,
        response: Response,
        state: Annotated[AppState, Depends(get_state)],
    ) -> dict[str, bool]:
        token = request.cookies.get(state.settings.cookie_name, "")
        if token:
            async with state.pool.connection() as conn:
                await delete_session_async(conn, token)
        response.delete_cookie(key=state.settings.cookie_name, path="/api")
        return {"ok": True}

    @app.get("/api/auth/me", response_model=UserMeOut)
    async def me(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> UserMeOut:
        async with state.pool.connection() as conn:
            projects = await _list_authorized_projects(conn, user)
        return UserMeOut(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            projects=projects,
        )

    @app.post("/api/auth/change-password", dependencies=[Depends(verify_csrf)])
    async def change_password(
        payload: ChangePasswordRequest,
        request: Request,
        response: Response,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> dict[str, bool]:
        try:
            new_hash = hash_password(payload.new_password)
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT password_hash FROM users WHERE id = %s", (user.id,))
                row = await cur.fetchone()
                if row is None or not verify_password(payload.current_password, str(row[0])):
                    raise HTTPException(status_code=400, detail="Senha atual incorreta.")
                await cur.execute(
                    "UPDATE users SET password_hash = %s, updated_at = now() WHERE id = %s",
                    (new_hash, user.id),
                )
            await revoke_user_sessions_async(conn, user.id)
            raw_token, _ = await create_session_async(
                conn,
                user_id=user.id,
                ttl_hours=state.settings.session_ttl_hours,
                user_agent=request.headers.get("user-agent", ""),
                ip_address=request.client.host if request.client else "",
            )

        response.set_cookie(
            key=state.settings.cookie_name,
            value=raw_token,
            httponly=True,
            secure=state.settings.cookie_secure,
            samesite="lax",
            path="/api",
            max_age=state.settings.session_ttl_hours * 3600,
        )
        return {"ok": True}

    # -------------------------
    # Chat SSE, Chunks, Mídia e Feedback
    # -------------------------
    @app.post("/api/chat", dependencies=[Depends(verify_csrf)])
    async def chat_stream(
        payload: ChatRequest,
        request: Request,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> StreamingResponse:
        profile, visibilities = resolve_rag_context(user.role, payload.prompt_profile)
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, payload.project_slug)

        async def event_generator() -> AsyncIterator[str]:
            t0 = time.perf_counter()
            turns = [ConversationTurn(role=h.role, content=h.content) for h in payload.history[-6:]]
            search_query = contextualize_search_query(payload.question, turns)
            keywords = extract_keywords(payload.question)
            comparison_terms = extract_comparison_terms(search_query)
            sub_queries = [search_query, *comparison_terms] if comparison_terms else [search_query]
            try:
                qvecs = await asyncio.gather(
                    *(state.embedder.aembed_one(q, client=state.http_client) for q in sub_queries)
                )
                qvec = qvecs[0]
            except EmbeddingError as exc:
                yield _sse_event("error", {"code": "retrieval_failed", "message": str(exc)})
                return

            filters = SearchFilters(
                project_id=project.id,
                allowed_visibilities=visibilities,
                source_types=payload.filters.source_types if payload.filters else None,
                doc_keys=payload.filters.doc_keys if payload.filters else None,
            )
            w_sem, w_lex = default_rrf_weights(profile)
            per_query_top = (
                max(3, state.settings.top_k // 2) if len(sub_queries) > 1 else state.settings.top_k
            )

            try:
                async with state.pool.connection() as conn:
                    chunk_lists = []
                    for q_text, q_vec in zip(sub_queries, qvecs, strict=True):
                        found = await search_hybrid_async(
                            conn,
                            q_text,
                            q_vec,
                            n=state.settings.candidates,
                            k=state.settings.rrf_k,
                            top=per_query_top,
                            filters=filters,
                            w_sem=w_sem,
                            w_lex=w_lex,
                            max_per_doc=state.settings.max_chunks_per_doc,
                            expand_neighbors=True,
                        )
                        chunk_lists.append(found)
                    chunks = (
                        merge_retrieved_chunks(chunk_lists, limit=state.settings.top_k)
                        if len(chunk_lists) > 1
                        else chunk_lists[0]
                    )
            except Exception as exc:
                yield _sse_event(
                    "error",
                    {"code": "retrieval_failed", "message": f"Erro na busca: {exc}"},
                )
                return

            # Short-circuit: abstenção imediata sem gastar cota do Gemini
            if should_short_circuit(
                chunks,
                min_cosine_sim=state.settings.min_cosine_sim,
                min_lexical_score=state.settings.min_lexical_score,
            ):
                make_short_circuit_answer()
                yield _sse_event("sources", {"sources": []})
                yield _sse_event("token", {"text": ABSTENTION_PHRASE})
                total_ms = int((time.perf_counter() - t0) * 1000)
                query_id = await _record_query_log(
                    state,
                    project_id=project.id,
                    user=user,
                    profile=profile,
                    question=payload.question,
                    qvec=qvec,
                    keywords=keywords,
                    retrieved_ids=[c.id for c in chunks],
                    cited_chunk_ids=[],
                    cited_doc_ids=[],
                    provider="short_circuit",
                    model="none",
                    ttft_ms=total_ms,
                    total_ms=total_ms,
                    abstained=True,
                    error_code=None,
                )
                yield _sse_event(
                    "done",
                    {
                        "query_id": query_id,
                        "used": [],
                        "abstained": True,
                        "short_circuited": True,
                        "profile": profile,
                        "metrics": {
                            "provider": "short_circuit",
                            "model": "none",
                            "ttft_ms": total_ms,
                            "total_ms": total_ms,
                        },
                    },
                )
                return

            built = build_prompt(
                project_name=project.name,
                profile=profile,
                question=payload.question,
                chunks=chunks,
                history=turns,
            )
            sources_out = format_sources(built.included_chunks, project_slug=project.slug)
            yield _sse_event(
                "sources",
                {"sources": [asdict(s) for s in sources_out]},
            )

            accumulated: list[str] = []
            try:
                async for tok in state.llm.generate(built.system, built.user):
                    if await request.is_disconnected():
                        return
                    accumulated.append(tok)
                    yield _sse_event("token", {"text": tok})
            except LLMError as exc:
                total_ms = int((time.perf_counter() - t0) * 1000)
                query_id = await _record_query_log(
                    state,
                    project_id=project.id,
                    user=user,
                    profile=profile,
                    question=payload.question,
                    qvec=qvec,
                    keywords=keywords,
                    retrieved_ids=[c.id for c in built.included_chunks],
                    cited_chunk_ids=[],
                    cited_doc_ids=[],
                    provider=state.llm.metrics.provider or state.llm.name,
                    model=state.llm.metrics.model or state.llm.model,
                    ttft_ms=None,
                    total_ms=total_ms,
                    abstained=False,
                    error_code=exc.code,
                )
                yield _sse_event(
                    "error",
                    {"query_id": query_id, "code": exc.code, "message": str(exc)},
                )
                return

            raw_answer = "".join(accumulated)
            processed = postprocess_answer(raw_answer, built.included_chunks)

            for diag in processed.diagrams:
                yield _sse_event("diagram", asdict(diag))

            metrics = state.llm.metrics
            ttft_ms = int(metrics.ttft_s * 1000) if metrics.ttft_s is not None else None
            total_ms = int((time.perf_counter() - t0) * 1000)
            provider_used = metrics.provider or state.llm.name
            model_used = metrics.model or state.llm.model

            query_id = await _record_query_log(
                state,
                project_id=project.id,
                user=user,
                profile=profile,
                question=payload.question,
                qvec=qvec,
                keywords=keywords,
                retrieved_ids=[c.id for c in built.included_chunks],
                cited_chunk_ids=processed.used_chunk_ids,
                cited_doc_ids=processed.used_doc_ids,
                provider=provider_used,
                model=model_used,
                ttft_ms=ttft_ms,
                total_ms=total_ms,
                abstained=processed.abstained,
                error_code=None,
            )

            yield _sse_event(
                "done",
                {
                    "query_id": query_id,
                    "used": processed.used_numbers,
                    "abstained": processed.abstained,
                    "short_circuited": False,
                    "profile": profile,
                    "metrics": {
                        "provider": provider_used,
                        "model": model_used,
                        "ttft_ms": ttft_ms,
                        "total_ms": total_ms,
                    },
                },
            )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/chunks/{chunk_id}", response_model=ChunkDetailOut)
    async def get_chunk_detail(
        chunk_id: int,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ChunkDetailOut:
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT c.id, p.slug, d.doc_key, c.doc_title, c.ordinal,
                           c.heading_path, c.source_type, c.visibility, c.content, c.metadata
                    FROM chunks c
                    JOIN projects p ON p.id = c.project_id
                    JOIN documents d ON d.id = c.document_id
                    WHERE c.id = %s
                    """,
                    (chunk_id,),
                )
                row = await cur.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Trecho não encontrado.")

            project_slug = str(row[1])
            vis_str = str(row[7])
            # Valida acesso ao projeto (previne IDOR entre projetos)
            await _resolve_authorized_project(conn, user, project_slug)
            # Valida visibilidade (cliente nunca pode ler chunk internal)
            if user.role == "cliente" and vis_str == "internal":
                raise HTTPException(status_code=403, detail="Acesso negado a trecho interno.")

        meta = as_str_dict(row[9])
        return ChunkDetailOut(
            id=int(row[0]),
            project_slug=project_slug,
            doc_key=str(row[2]),
            doc_title=str(row[3]),
            ordinal=int(row[4]),
            heading_path=str(row[5]),
            source_type=str(row[6]),
            visibility="internal" if vis_str == "internal" else "public",
            content=str(row[8]),
            metadata=meta,
        )

    @app.get("/api/media/{project_slug}/{media_path:path}")
    async def get_project_media(
        project_slug: str,
        media_path: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> FileResponse:
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, project_slug)
            if user.role == "cliente":
                # Garante que a imagem está vinculada a pelo menos um chunk público do projeto
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT 1
                        FROM chunks
                        WHERE project_id = %s
                          AND visibility = 'public'
                          AND metadata->'images' @> %s::jsonb
                        LIMIT 1
                        """,
                        (project.id, json.dumps([{"rel_path": media_path}])),
                    )
                    if await cur.fetchone() is None:
                        raise HTTPException(status_code=403, detail="Acesso negado à mídia.")

        media_root = (state.settings.build_dir / project_slug / "media").resolve()
        candidate = (media_root / media_path).resolve()
        try:
            candidate.relative_to(media_root)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Caminho de mídia inválido.") from exc
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail="Imagem não encontrada.")
        return FileResponse(candidate)

    @app.post("/api/feedback", dependencies=[Depends(verify_csrf)])
    async def submit_feedback(
        payload: FeedbackRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> dict[str, bool]:
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE query_logs
                    SET feedback = %s,
                        feedback_comment = %s
                    WHERE id = %s AND user_id = %s
                    RETURNING id
                    """,
                    (payload.feedback, payload.comment, payload.query_id, user.id),
                )
                if await cur.fetchone() is None:
                    raise HTTPException(status_code=404, detail="Consulta não encontrada.")
            await conn.commit()
        return {"ok": True}

    # -------------------------
    # Projetos, Documentos, Origem (Local/Nuvem) e Reindexação
    # -------------------------
    @app.get("/api/projects", response_model=list[ProjectOut])
    async def list_projects(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> list[ProjectOut]:
        async with state.pool.connection() as conn:
            return await _list_authorized_projects(conn, user)

    @app.post(
        "/api/projects",
        response_model=ProjectOut,
        status_code=201,
        dependencies=[Depends(verify_csrf)],
    )
    async def create_project(
        payload: ProjectCreateRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ProjectOut:
        if not can_manage_projects(user.role):
            raise HTTPException(status_code=403, detail="Sem permissão para criar projetos.")
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1 FROM projects WHERE slug = %s", (payload.slug,))
                if await cur.fetchone() is not None:
                    raise HTTPException(status_code=409, detail="Já existe projeto com este slug.")
                await cur.execute(
                    """
                    INSERT INTO projects (slug, name, description)
                    VALUES (%s, %s, %s)
                    RETURNING id, slug, name, description, is_active
                    """,
                    (payload.slug, payload.name.strip(), payload.description.strip()),
                )
                row = await cur.fetchone()
                assert row is not None
                await cur.execute(
                    """
                    INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
                    VALUES (%s, 'project.create', 'project', %s, %s::jsonb)
                    """,
                    (user.id, payload.slug, json.dumps({"name": payload.name.strip()})),
                )
            await conn.commit()

        proj_dir = state.settings.corpus_dir / payload.slug
        for sub in ("docx", "md", "mermaid", "pdf"):
            (proj_dir / sub).mkdir(parents=True, exist_ok=True)

        return ProjectOut(
            id=int(row[0]),
            slug=str(row[1]),
            name=str(row[2]),
            description=str(row[3]),
            is_active=bool(row[4]),
            source_kind="local",
        )

    @app.patch(
        "/api/projects/{slug}", response_model=ProjectOut, dependencies=[Depends(verify_csrf)]
    )
    async def update_project(
        slug: str,
        payload: ProjectUpdateRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ProjectOut:
        if not can_manage_projects(user.role):
            raise HTTPException(status_code=403, detail="Sem permissão para editar projetos.")
        if payload.is_active is False and not can_delete_projects(user.role):
            raise HTTPException(
                status_code=403,
                detail="Apenas administradores podem desativar projetos.",
            )
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT id, name, description, is_active FROM projects WHERE slug = %s",
                    (slug,),
                )
                existing = await cur.fetchone()
                if existing is None:
                    raise HTTPException(status_code=404, detail="Projeto não encontrado.")
                new_name = payload.name.strip() if payload.name is not None else str(existing[1])
                new_desc = (
                    payload.description.strip()
                    if payload.description is not None
                    else str(existing[2])
                )
                new_active = (
                    payload.is_active if payload.is_active is not None else bool(existing[3])
                )
                await cur.execute(
                    """
                    UPDATE projects
                    SET name = %s, description = %s, is_active = %s, updated_at = now()
                    WHERE slug = %s
                    """,
                    (new_name, new_desc, new_active, slug),
                )
                await cur.execute(
                    """
                    INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
                    VALUES (%s, 'project.update', 'project', %s, %s::jsonb)
                    """,
                    (
                        user.id,
                        slug,
                        json.dumps({"name": new_name, "is_active": new_active}),
                    ),
                )
            await conn.commit()
            projects = await _list_authorized_projects(conn, user)
        matched = next((p for p in projects if p.slug == slug), None)
        assert matched is not None
        return matched

    @app.delete("/api/projects/{slug}", dependencies=[Depends(verify_csrf)])
    async def delete_project(
        slug: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> dict[str, bool]:
        if not can_delete_projects(user.role):
            raise HTTPException(
                status_code=403,
                detail="Apenas administradores podem excluir projetos.",
            )
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM projects WHERE slug = %s RETURNING id", (slug,))
                row = await cur.fetchone()
                if row is None:
                    raise HTTPException(status_code=404, detail="Projeto não encontrado.")
                proj_id = int(row[0])
                await cur.execute(
                    "DELETE FROM app_secrets WHERE key = %s",
                    (f"project:{proj_id}:source_credentials",),
                )
                await cur.execute(
                    """
                    INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
                    VALUES (%s, 'project.delete', 'project', %s, '{}'::jsonb)
                    """,
                    (user.id, slug),
                )
            await conn.commit()
        return {"ok": True}

    @app.get("/api/projects/{slug}/documents", response_model=list[DocumentOut])
    async def list_project_documents(
        slug: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> list[DocumentOut]:
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, slug)
            vis_clause = "AND d.visibility = 'public'" if user.role == "cliente" else ""
            async with conn.cursor() as cur:
                await cur.execute(
                    trusted_sql(
                        f"""
                        SELECT d.id, d.doc_key, d.title, d.source_path, d.source_type,
                               d.visibility, COUNT(c.id) AS chunks_cnt, d.ingested_at
                        FROM documents d
                        LEFT JOIN chunks c ON c.document_id = d.id
                        WHERE d.project_id = %s AND d.is_active = true {vis_clause}
                        GROUP BY d.id
                        ORDER BY d.title ASC, d.doc_key ASC
                        """
                    ),
                    (project.id,),
                )
                rows = await cur.fetchall()
        return [
            DocumentOut(
                id=int(r[0]),
                doc_key=str(r[1]),
                title=str(r[2] or r[1]),
                source_path=str(r[3]),
                source_type=str(r[4]),
                visibility="internal" if str(r[5]) == "internal" else "public",
                chunk_count=int(r[6]),
                ingested_at=r[7],
            )
            for r in rows
        ]

    @app.get("/api/projects/{slug}/source", response_model=ProjectSourceOut)
    async def get_project_source(
        slug: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ProjectSourceOut:
        if not can_manage_projects(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, slug)
            st = await get_project_source_status_async(
                conn,
                project_id=project.id,
                project_slug=project.slug,
            )
        return ProjectSourceOut(**asdict(st))

    @app.post(
        "/api/projects/{slug}/source/test",
        response_model=ConnectionTestOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def test_project_source(
        slug: str,
        payload: ProjectSourceUpdateRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ConnectionTestOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(
                status_code=403,
                detail="Apenas administradores podem testar credenciais de origem.",
            )
        try:
            src = build_corpus_source(
                kind=payload.source_kind,
                config=payload.source_config,
                credentials=payload.credentials,
                corpus_root=state.settings.corpus_dir,
                default_slug=slug,
            )
            ok, msg = await asyncio.to_thread(src.test_connection)
            return ConnectionTestOut(ok=ok, message=msg)
        except (SourceSecurityError, ValueError) as exc:
            return ConnectionTestOut(ok=False, message=str(exc))

    @app.put(
        "/api/projects/{slug}/source",
        response_model=ProjectSourceOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def update_project_source(
        slug: str,
        payload: ProjectSourceUpdateRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ProjectSourceOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(
                status_code=403,
                detail="Apenas administradores podem configurar a origem dos arquivos.",
            )
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, slug)
            try:
                st = await update_project_source_async(
                    conn,
                    actor=user,
                    app_secret_key=state.settings.app_secret_key,
                    corpus_root=state.settings.corpus_dir,
                    project_id=project.id,
                    project_slug=project.slug,
                    source_kind=payload.source_kind,
                    source_config=payload.source_config,
                    credentials=payload.credentials,
                )
            except (SourceSecurityError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except PermissionDeniedError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        return ProjectSourceOut(**asdict(st))

    @app.post(
        "/api/projects/{slug}/reindex",
        response_model=ReindexStatusOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def trigger_reindex(
        slug: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        force: bool = False,
    ) -> ReindexStatusOut:
        if not can_manage_projects(user.role):
            raise HTTPException(status_code=403, detail="Sem permissão para reindexar.")
        async with state.pool.connection() as conn:
            project = await _resolve_authorized_project(conn, user, slug)

        lock = state.reindex_locks.setdefault(slug, asyncio.Lock())
        if lock.locked():
            raise HTTPException(
                status_code=409, detail="Reindexação já em andamento para este projeto."
            )

        job = ReindexJobState(
            project_slug=slug,
            status="running",
            started_at=datetime.now(UTC),
        )
        state.reindex_jobs[slug] = job

        def _sync_worker() -> tuple[int, int]:
            with connect_sync(state.settings.database_url) as sync_conn:
                kind, cfg, creds = load_project_source_credentials_sync(
                    sync_conn,
                    app_secret_key=state.settings.app_secret_key,
                    project_id=project.id,
                    project_slug=slug,
                )
                src = build_corpus_source(
                    kind=kind,
                    config=cfg,
                    credentials=creds,
                    corpus_root=state.settings.corpus_dir,
                    default_slug=slug,
                )
                rep = ingest_project(
                    sync_conn,
                    project_slug=slug,
                    corpus_root=state.settings.corpus_dir,
                    build_root=state.settings.build_dir,
                    embedder=state.embedder,
                    source=src,
                    force=force,
                )
                return (rep.ingested_docs, rep.total_chunks)

        async def _runner() -> None:
            async with lock:
                try:
                    ing_docs, tot_chunks = await asyncio.to_thread(_sync_worker)
                    job.status = "completed"
                    job.ingested_docs = ing_docs
                    job.total_chunks = tot_chunks
                    job.finished_at = datetime.now(UTC)
                except Exception as exc:
                    job.status = "failed"
                    job.error = str(exc)
                    job.finished_at = datetime.now(UTC)

        asyncio.create_task(_runner())
        return ReindexStatusOut(**asdict(job))

    @app.get("/api/projects/{slug}/reindex/status", response_model=ReindexStatusOut)
    async def get_reindex_status(
        slug: str,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> ReindexStatusOut:
        if not can_manage_projects(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito.")
        job = state.reindex_jobs.get(slug) or ReindexJobState(project_slug=slug)
        return ReindexStatusOut(**asdict(job))

    # -------------------------
    # Gestão de Usuários
    # -------------------------
    @app.get("/api/users", response_model=list[UserOut])
    async def list_users(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> list[UserOut]:
        if user.role not in ("admin", "suporte"):
            raise HTTPException(status_code=403, detail="Sem permissão para listar usuários.")
        role_clause = "WHERE u.role = 'cliente'" if user.role == "suporte" else ""
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    trusted_sql(
                        f"""
                        SELECT u.id, u.email, u.name, u.role, u.is_active,
                               u.created_at, u.last_login_at,
                               COALESCE(
                                 array_agg(p.slug ORDER BY p.slug)
                                 FILTER (WHERE p.slug IS NOT NULL),
                                 '{{}}'
                               )
                        FROM users u
                        LEFT JOIN user_projects up ON up.user_id = u.id
                        LEFT JOIN projects p ON p.id = up.project_id
                        {role_clause}
                        GROUP BY u.id
                        ORDER BY u.created_at DESC
                        """
                    )
                )
                rows = await cur.fetchall()
        return [
            UserOut(
                id=int(r[0]),
                email=str(r[1]),
                name=str(r[2]),
                role=parse_role(str(r[3])),
                is_active=bool(r[4]),
                created_at=r[5],
                last_login_at=r[6],
                project_slugs=[str(s) for s in as_obj_list(r[7])],
            )
            for r in rows
        ]

    @app.post(
        "/api/users", response_model=UserOut, status_code=201, dependencies=[Depends(verify_csrf)]
    )
    async def create_user(
        payload: UserCreateRequest,
        actor: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> UserOut:
        if not can_manage_user(actor.role, target_current_role=None, target_new_role=payload.role):
            raise HTTPException(
                status_code=403,
                detail="Sem permissão para criar usuário com esta role.",
            )
        try:
            email = normalize_email(payload.email)
            pw_hash = hash_password(payload.password)
        except (ValueError, PasswordPolicyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1 FROM users WHERE email = %s", (email,))
                if await cur.fetchone() is not None:
                    raise HTTPException(status_code=409, detail="E-mail já cadastrado.")
                await cur.execute(
                    """
                    INSERT INTO users (email, name, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, created_at
                    """,
                    (email, payload.name.strip(), pw_hash, payload.role),
                )
                u_row = await cur.fetchone()
                assert u_row is not None
                new_uid = int(u_row[0])
                created_at = u_row[1]

                linked_slugs: list[str] = []
                if payload.project_slugs:
                    await cur.execute(
                        "SELECT id, slug FROM projects WHERE slug = ANY(%s)",
                        (payload.project_slugs,),
                    )
                    for pid, pslug in await cur.fetchall():
                        await cur.execute(
                            """
                            INSERT INTO user_projects (user_id, project_id)
                            VALUES (%s, %s)
                            ON CONFLICT DO NOTHING
                            """,
                            (new_uid, int(pid)),
                        )
                        linked_slugs.append(str(pslug))

                await cur.execute(
                    """
                    INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
                    VALUES (%s, 'user.create', 'user', %s, %s::jsonb)
                    """,
                    (
                        actor.id,
                        str(new_uid),
                        json.dumps(
                            {"email": email, "role": payload.role, "projects": linked_slugs}
                        ),
                    ),
                )
            await conn.commit()

        return UserOut(
            id=new_uid,
            email=email,
            name=payload.name.strip(),
            role=payload.role,
            is_active=True,
            project_slugs=sorted(linked_slugs),
            created_at=created_at,
        )

    @app.patch(
        "/api/users/{target_id}", response_model=UserOut, dependencies=[Depends(verify_csrf)]
    )
    async def update_user(
        target_id: int,
        payload: UserUpdateRequest,
        actor: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> UserOut:
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id, email, name, role, is_active, created_at, last_login_at
                    FROM users
                    WHERE id = %s
                    """,
                    (target_id,),
                )
                existing = await cur.fetchone()
                if existing is None:
                    raise HTTPException(status_code=404, detail="Usuário não encontrado.")

                cur_role = parse_role(str(existing[3]))
                new_role = payload.role if payload.role is not None else cur_role
                if not can_manage_user(
                    actor.role,
                    target_current_role=cur_role,
                    target_new_role=new_role,
                ):
                    raise HTTPException(
                        status_code=403,
                        detail="Sem permissão para alterar este usuário ou atribuir esta role.",
                    )

                new_active = (
                    payload.is_active if payload.is_active is not None else bool(existing[4])
                )
                # Impedir remoção ou rebaixamento do último admin ativo
                if cur_role == "admin" and (new_role != "admin" or not new_active):
                    await cur.execute(
                        """
                        SELECT COUNT(*)
                        FROM users
                        WHERE role = 'admin' AND is_active = true AND id <> %s
                        """,
                        (target_id,),
                    )
                    other_admins_row = await cur.fetchone()
                    if not other_admins_row or int(other_admins_row[0]) == 0:
                        raise HTTPException(
                            status_code=400,
                            detail="Não é permitido remover o único administrador ativo.",
                        )

                new_name = payload.name.strip() if payload.name is not None else str(existing[2])
                revoke_sessions = (new_role != cur_role) or (not new_active)

                if payload.password is not None:
                    try:
                        pw_hash = hash_password(payload.password)
                    except PasswordPolicyError as exc:
                        raise HTTPException(status_code=400, detail=str(exc)) from exc
                    await cur.execute(
                        """
                        UPDATE users
                        SET name = %s, role = %s, is_active = %s,
                            password_hash = %s, updated_at = now()
                        WHERE id = %s
                        """,
                        (new_name, new_role, new_active, pw_hash, target_id),
                    )
                    revoke_sessions = True
                else:
                    await cur.execute(
                        """
                        UPDATE users
                        SET name = %s, role = %s, is_active = %s, updated_at = now()
                        WHERE id = %s
                        """,
                        (new_name, new_role, new_active, target_id),
                    )

                if payload.project_slugs is not None:
                    await cur.execute("DELETE FROM user_projects WHERE user_id = %s", (target_id,))
                    if payload.project_slugs:
                        await cur.execute(
                            "SELECT id FROM projects WHERE slug = ANY(%s)",
                            (payload.project_slugs,),
                        )
                        for (pid,) in await cur.fetchall():
                            await cur.execute(
                                """
                                INSERT INTO user_projects (user_id, project_id)
                                VALUES (%s, %s)
                                ON CONFLICT DO NOTHING
                                """,
                                (target_id, int(pid)),
                            )
                    revoke_sessions = True

                if revoke_sessions:
                    await revoke_user_sessions_async(conn, target_id)

                await cur.execute(
                    """
                    SELECT COALESCE(
                      array_agg(p.slug ORDER BY p.slug) FILTER (WHERE p.slug IS NOT NULL),
                      '{}'
                    )
                    FROM user_projects up
                    JOIN projects p ON p.id = up.project_id
                    WHERE up.user_id = %s
                    """,
                    (target_id,),
                )
                p_row = await cur.fetchone()
                linked_slugs = [str(s) for s in as_obj_list(p_row[0] if p_row is not None else [])]

                await cur.execute(
                    """
                    INSERT INTO audit_logs (actor_user_id, action, target_type, target_id, details)
                    VALUES (%s, 'user.update', 'user', %s, %s::jsonb)
                    """,
                    (
                        actor.id,
                        str(target_id),
                        json.dumps(
                            {
                                "role": new_role,
                                "is_active": new_active,
                                "projects": linked_slugs,
                                "password_reset": payload.password is not None,
                            }
                        ),
                    ),
                )
            await conn.commit()

        return UserOut(
            id=target_id,
            email=str(existing[1]),
            name=new_name,
            role=new_role,
            is_active=new_active,
            project_slugs=linked_slugs,
            created_at=existing[5],
            last_login_at=existing[6],
        )

    # -------------------------
    # Configurações Globais (Rotação Gemini + Auditoria) e Health
    # -------------------------
    @app.get("/api/admin/settings/gemini", response_model=GeminiSettingsOut)
    async def get_gemini_settings(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> GeminiSettingsOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
        async with state.pool.connection() as conn:
            st = await get_gemini_status_async(
                conn,
                env_api_key=state.settings.gemini_api_key,
                env_model=state.settings.gemini_model,
            )
        return GeminiSettingsOut(**asdict(st))

    @app.post(
        "/api/admin/settings/gemini/models",
        response_model=GeminiModelsOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def get_gemini_models(
        payload: GeminiModelsRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> GeminiModelsOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
        candidate_key = (payload.api_key or "").strip()
        if not candidate_key:
            async with state.pool.connection() as conn:
                candidate_key, _, _ = await get_gemini_credentials_async(
                    conn,
                    app_secret_key=state.settings.app_secret_key,
                    env_api_key=state.settings.gemini_api_key,
                    env_model=state.settings.gemini_model,
                )
        if not candidate_key:
            return GeminiModelsOut(
                ok=False,
                models=[],
                message="Informe uma chave de API para carregar os modelos.",
            )
        ok, items, msg = await list_gemini_models(candidate_key)
        return GeminiModelsOut(
            ok=ok,
            models=[GeminiModelItem(id=mid, display_name=dname) for mid, dname in items],
            message=msg,
        )

    @app.post(
        "/api/admin/settings/gemini/test",
        response_model=ConnectionTestOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def test_gemini_key(
        payload: GeminiKeyTestRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    ) -> ConnectionTestOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
        ok, msg = await validate_gemini_api_key(payload.api_key, payload.model)
        return ConnectionTestOut(ok=ok, message=msg)

    @app.put(
        "/api/admin/settings/gemini",
        response_model=GeminiSettingsOut,
        dependencies=[Depends(verify_csrf)],
    )
    async def rotate_gemini_key(
        payload: GeminiKeyRotateRequest,
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
    ) -> GeminiSettingsOut:
        if not can_rotate_secrets(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
        if payload.validate_before_save:
            ok, msg = await validate_gemini_api_key(payload.api_key, payload.model)
            if not ok:
                raise HTTPException(status_code=400, detail=f"Validação da chave falhou: {msg}")
        async with state.pool.connection() as conn:
            st = await rotate_gemini_key_async(
                conn,
                actor=user,
                app_secret_key=state.settings.app_secret_key,
                new_api_key=payload.api_key,
                model=payload.model,
            )
        await state.gemini_llm.reload(payload.api_key, payload.model)
        return GeminiSettingsOut(**asdict(st))

    @app.get("/api/admin/audit-logs", response_model=list[AuditLogOut])
    async def list_audit_logs(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[AuditLogOut]:
        if not can_rotate_secrets(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a administradores.")
        async with state.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT a.id, a.created_at, u.email, a.action,
                           a.target_type, a.target_id, a.details
                    FROM audit_logs a
                    LEFT JOIN users u ON u.id = a.actor_user_id
                    ORDER BY a.created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = await cur.fetchall()
        return [
            AuditLogOut(
                id=int(r[0]),
                created_at=r[1],
                actor_email=str(r[2]) if r[2] is not None else None,
                action=str(r[3]),
                target_type=str(r[4]),
                target_id=str(r[5]),
                details=as_str_dict(r[6]),
            )
            for r in rows
        ]

    @app.get("/api/health")
    async def health(state: Annotated[AppState, Depends(get_state)]) -> dict[str, Any]:
        db_ok = False
        try:
            async with state.pool.connection() as conn, conn.cursor() as cur:
                await cur.execute("SELECT 1")
                db_ok = (await cur.fetchone()) is not None
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "db": db_ok,
            "llm_provider": state.settings.llm_provider,
            "gemini_configured": state.gemini_llm.is_configured(),
        }

    # -------------------------
    # Dashboard de Analytics (Admin e Suporte)
    # -------------------------
    def _parse_analytics_filters(
        from_dt: datetime | None = None,
        to_dt: datetime | None = None,
        granularity: Granularity = "day",
        projects: str | None = None,
        roles: str | None = None,
        prompt_profiles: str | None = None,
        answer_status: Annotated[AnswerStatusFilter | None, Query(alias="status")] = None,
        feedback: FeedbackFilter | None = None,
        provider: str | None = None,
        term: str | None = None,
    ) -> AnalyticsFilters:
        return AnalyticsFilters(
            from_dt=from_dt,
            to_dt=to_dt,
            granularity=granularity,
            project_slugs=[s.strip() for s in projects.split(",") if s.strip()]
            if projects
            else None,
            roles=[s.strip() for s in roles.split(",") if s.strip()] if roles else None,
            prompt_profiles=[s.strip() for s in prompt_profiles.split(",") if s.strip()]
            if prompt_profiles
            else None,
            status=answer_status,
            feedback=feedback,
            provider=provider.strip() if provider and provider.strip() else None,
            term=term.strip() if term and term.strip() else None,
        )

    @app.get("/api/analytics/overview")
    async def analytics_overview(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            return await fetch_overview_async(conn, filters)

    @app.get("/api/analytics/wordcloud")
    async def analytics_wordcloud(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
        limit: Annotated[int, Query(ge=5, le=120)] = 60,
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            words = await fetch_wordcloud_async(conn, filters, limit=limit)
        return {"words": words}

    @app.get("/api/analytics/question-segments")
    async def analytics_question_segments(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
        sort: SegmentSort = "volume",
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            segments = await fetch_question_segments_async(conn, filters, sort_by=sort)
        return {"segments": [asdict(s) for s in segments]}

    @app.get("/api/analytics/timeseries")
    async def analytics_timeseries(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            series = await fetch_timeseries_async(conn, filters)
        return {"series": series}

    @app.get("/api/analytics/top-documents")
    async def analytics_top_documents(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            docs = await fetch_top_documents_async(conn, filters)
        return {"documents": docs}

    @app.get("/api/analytics/queries")
    async def analytics_queries(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            return await fetch_queries_page_async(conn, filters, limit=limit, offset=offset)

    @app.get("/api/analytics/export-eval")
    async def analytics_export_eval(
        user: Annotated[AuthenticatedUser, Depends(get_current_user)],
        state: Annotated[AppState, Depends(get_state)],
        filters: Annotated[AnalyticsFilters, Depends(_parse_analytics_filters)],
    ) -> PlainTextResponse:
        if not can_access_analytics(user.role):
            raise HTTPException(status_code=403, detail="Acesso restrito a Admin e Suporte.")
        async with state.pool.connection() as conn:
            yaml_str = await export_eval_yaml_async(conn, filters)
        return PlainTextResponse(
            content=yaml_str,
            media_type="application/x-yaml",
            headers={"Content-Disposition": 'attachment; filename="exported-questions.yaml"'},
        )

    return app


async def _record_query_log(
    state: AppState,
    *,
    project_id: int,
    user: AuthenticatedUser,
    profile: Literal["cliente", "suporte"],
    question: str,
    qvec: NDArray[np.float32],
    keywords: list[str],
    retrieved_ids: list[int],
    cited_chunk_ids: list[int],
    cited_doc_ids: list[int],
    provider: str,
    model: str,
    ttft_ms: int | None,
    total_ms: int | None,
    abstained: bool,
    error_code: str | None,
) -> int:
    """Grava telemetria da consulta em query_logs em conexão rápida separada."""
    async with state.pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO query_logs (
                  project_id, user_id, user_role, prompt_profile, question,
                  question_embedding, keywords, retrieved_chunk_ids, cited_chunk_ids,
                  cited_doc_ids, provider, model, ttft_ms, total_ms, abstained, error_code
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    project_id,
                    user.id,
                    user.role,
                    profile,
                    question,
                    qvec,
                    keywords,
                    retrieved_ids,
                    cited_chunk_ids,
                    cited_doc_ids,
                    provider,
                    model,
                    ttft_ms,
                    total_ms,
                    abstained,
                    error_code,
                ),
            )
            row = await cur.fetchone()
            assert row is not None
            qid = int(row[0])
        await conn.commit()
    return qid


def build_production_app() -> FastAPI:
    """Entrypoint factory para uvicorn --factory rag.api.app:build_production_app."""
    return create_app()
