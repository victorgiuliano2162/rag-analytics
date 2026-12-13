"""CLI (Typer + Rich) para operação, ingestão, busca, diagnóstico, gestão e servidor."""

import asyncio
import time
from pathlib import Path
from typing import Annotated

import httpx
import psycopg
import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from rag.answer import postprocess_answer
from rag.auth.passwords import hash_password, normalize_email
from rag.auth.secrets import (
    get_gemini_credentials_sync,
    load_project_source_credentials_sync,
)
from rag.auth.sessions import revoke_user_sessions_sync
from rag.db import apply_migrations, connect_sync
from rag.diagnostics.corpus import run_corpus_diagnostics
from rag.diagnostics.retrieval import evaluate_retrieval, load_eval_questions
from rag.embeddings import OllamaEmbedder
from rag.ingest.convert import resolve_pandoc_binary
from rag.ingest.pipeline import build_inventory, ingest_project
from rag.ingest.sources import build_corpus_source
from rag.llm.factory import build_llm_providers
from rag.prompt import ABSTENTION_PHRASE, build_prompt
from rag.settings import LLMProviderName, get_settings
from rag.store import (
    PromptProfile,
    SearchFilters,
    SearchMode,
    Visibility,
    default_rrf_weights,
    ensure_project,
    get_project_by_slug,
    search_hybrid,
    search_lexical,
    search_vector,
    should_short_circuit,
)

app = typer.Typer(help="RAG Analytics CLI — ingestão, busca, diagnóstico, gestão e servidor.")
db_app = typer.Typer(help="Comandos de banco de dados e migrações.")
diagnose_app = typer.Typer(help="Comandos de diagnóstico do corpus.")
eval_app = typer.Typer(help="Comandos de avaliação de recuperação.")
users_app = typer.Typer(help="Bootstrap e manutenção de usuários.")
projects_app = typer.Typer(help="Gestão de projetos via CLI.")

app.add_typer(db_app, name="db")
app.add_typer(diagnose_app, name="diagnose")
app.add_typer(eval_app, name="eval")
app.add_typer(users_app, name="users")
app.add_typer(projects_app, name="projects")

console = Console()


@db_app.command("migrate")
def cmd_db_migrate() -> None:
    """Aplica migrações SQL pendentes no PostgreSQL."""
    settings = get_settings()
    applied = apply_migrations(settings.database_url, settings.migrations_dir)
    if applied:
        for fname in applied:
            console.print(f"[green]✔[/green] Migração aplicada: [bold]{fname}[/bold]")
    else:
        console.print("[cyan]Nenhuma migração pendente.[/cyan]")


@app.command("doctor")
def cmd_doctor() -> None:
    """Valida banco, extensões, Ollama, bge-m3 (1024 dims), Fernet, Pandoc e Gemini."""
    settings = get_settings()
    table = Table(title="RAG Analytics — Verificação de Ambiente (rag doctor)")
    table.add_column("Componente", style="bold")
    table.add_column("Status", justify="center")
    table.add_column("Detalhes")

    failed = False

    def add_row(name: str, ok: bool, detail: str, *, warn_only: bool = False) -> None:
        nonlocal failed
        if ok:
            table.add_row(name, "[green]✔[/green]", detail)
        elif warn_only:
            table.add_row(name, "[yellow]![/yellow]", detail)
        else:
            failed = True
            table.add_row(name, "[red]✘[/red]", detail)

    # 1. Postgres + extensões vector & unaccent
    gemini_db_status = ""
    try:
        with psycopg.connect(settings.database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT extname FROM pg_extension WHERE extname IN ('vector', 'unaccent')")
            exts = {str(r[0]) for r in cur.fetchall()}
            has_both = {"vector", "unaccent"}.issubset(exts)
            ext_list = ", ".join(sorted(exts)) or "nenhuma — rode rag db migrate"
            add_row(
                "PostgreSQL + pgvector/unaccent",
                has_both,
                f"Conectado (extensões: {ext_list})",
            )
            cur.execute("SELECT to_regclass('public.app_secrets')")
            reg_row = cur.fetchone()
            if reg_row is not None and reg_row[0] is not None:
                cur.execute("SELECT key_hint FROM app_secrets WHERE key = 'gemini_api_key'")
                s_row = cur.fetchone()
                if s_row:
                    gemini_db_status = f"Configurada no banco ({s_row[0]})"
    except Exception as exc:
        add_row("PostgreSQL + pgvector/unaccent", False, f"Erro de conexão: {exc}")

    # 2. Ollama + bge-m3
    ollama_has_model = False
    try:
        resp = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=10.0)
        resp.raise_for_status()
        models = [str(m.get("name", "")) for m in resp.json().get("models", [])]
        ollama_has_model = any(
            m == settings.embed_model or m.startswith(f"{settings.embed_model}:") for m in models
        )
        add_row(
            f"Ollama ({settings.embed_model})",
            ollama_has_model,
            f"Modelos: {', '.join(models) or 'nenhum'}",
        )
    except Exception as exc:
        add_row(f"Ollama ({settings.embed_model})", False, f"Inacessível: {exc}")

    # 3. Teste de dimensão do embedding (1024)
    if ollama_has_model:
        try:
            embedder = OllamaEmbedder(
                base_url=settings.ollama_url,
                model=settings.embed_model,
                expected_dim=settings.embed_dim,
            )
            vec = embedder.embed_one("Frase de verificação do rag doctor.")
            add_row(
                "Embedding de teste",
                vec.shape == (settings.embed_dim,),
                f"Vetor gerado com {vec.shape[0]} dimensões",
            )
        except Exception as exc:
            add_row("Embedding de teste", False, str(exc))
    else:
        add_row("Embedding de teste", False, "Pulado (modelo ausente no Ollama)")

    # 4. Pandoc
    try:
        p_bin = resolve_pandoc_binary()
        add_row("Pandoc (.docx -> GFM)", True, p_bin)
    except Exception as exc:
        add_row("Pandoc (.docx -> GFM)", False, str(exc))

    # 5. APP_SECRET_KEY (Fernet)
    fernet_ok = settings.is_valid_fernet_key()
    add_row(
        "APP_SECRET_KEY (Fernet)",
        fernet_ok,
        "Chave Fernet válida" if fernet_ok else "Inválida ou não configurada no .env",
    )

    # 6. Gemini API Key (aviso se ainda não configurada)
    if gemini_db_status:
        add_row("Gemini API Key", True, gemini_db_status)
    elif settings.gemini_api_key.strip():
        add_row(
            "Gemini API Key",
            True,
            f"Configurada via .env (...{settings.gemini_api_key.strip()[-4:]})",
        )
    else:
        add_row(
            "Gemini API Key",
            False,
            "Ainda não configurada (configure via interface Admin ou GEMINI_API_KEY)",
            warn_only=True,
        )

    console.print(table)
    if failed:
        raise typer.Exit(code=1)


@app.command("inventory")
def cmd_inventory(
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
) -> None:
    """Lista arquivos, tipos, visibilidade e duplicatas de um projeto."""
    settings = get_settings()
    slug = project or settings.default_project
    proj_dir = settings.corpus_dir / slug
    manifest, items = build_inventory(proj_dir, slug)

    table = Table(title=f"Inventário — {manifest.name} ({slug})")
    table.add_column("Doc Key")
    table.add_column("Caminho")
    table.add_column("Tipo")
    table.add_column("Visibilidade")
    table.add_column("Tamanho", justify="right")
    table.add_column("Status")

    for it in items:
        st = (
            f"[yellow]Ignorado ({it.duplicate_of})[/yellow]"
            if it.ignored
            else "[green]Ativo[/green]"
        )
        table.add_row(
            it.doc_key,
            it.rel_path,
            it.source_type,
            it.visibility,
            f"{it.size_bytes} B",
            st,
        )
    console.print(table)


@app.command("ingest")
def cmd_ingest(
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
    all_projects: Annotated[bool, typer.Option("--all")] = False,
    force: Annotated[bool, typer.Option("--force")] = False,
) -> None:
    """Converte, fatia, gera embeddings e indexa documentos no PostgreSQL."""
    settings = get_settings()
    embedder = OllamaEmbedder(
        base_url=settings.ollama_url,
        model=settings.embed_model,
        expected_dim=settings.embed_dim,
    )
    if all_projects:
        slugs = sorted(
            p.name
            for p in settings.corpus_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".")
        )
    else:
        slugs = [project or settings.default_project]

    with connect_sync(settings.database_url) as conn:
        for slug in slugs:
            existing_proj = get_project_by_slug(conn, slug)
            src = None
            if existing_proj is not None and settings.is_valid_fernet_key():
                kind, cfg, creds = load_project_source_credentials_sync(
                    conn,
                    app_secret_key=settings.app_secret_key,
                    project_id=existing_proj.id,
                    project_slug=slug,
                )
                src = build_corpus_source(
                    kind=kind,
                    config=cfg,
                    credentials=creds,
                    corpus_root=settings.corpus_dir,
                    default_slug=slug,
                )
            rep = ingest_project(
                conn,
                project_slug=slug,
                corpus_root=settings.corpus_dir,
                build_root=settings.build_dir,
                embedder=embedder,
                source=src,
                force=force,
            )
            console.print(
                f"[green]✔[/green] Projeto [bold]{slug}[/bold]: "
                f"{rep.ingested_docs} indexado(s), {rep.skipped_docs} inalterado(s), "
                f"{rep.total_chunks} chunk(s) ({rep.mermaid_chunks} Mermaid) "
                f"em {rep.elapsed_s:.2f}s."
            )
            for w in rep.warnings:
                console.print(f"  [yellow]Aviso:[/yellow] {w}")


@app.command("stats")
def cmd_stats(
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
) -> None:
    """Mostra estatísticas resumidas dos documentos e chunks do projeto."""
    settings = get_settings()
    slug = project or settings.default_project
    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado no banco.[/red]")
            raise typer.Exit(code=1)
        diag = run_corpus_diagnostics(conn, project_id=proj.id, project_slug=slug)

    table = Table(title=f"Estatísticas — {proj.name} ({slug})")
    table.add_column("Métrica", style="bold")
    table.add_column("Valor")
    table.add_row("Documentos por tipo", str(diag.docs_by_type))
    table.add_row("Documentos por visibilidade", str(diag.docs_by_visibility))
    table.add_row("Total de chunks", str(diag.total_chunks))
    table.add_row("Chunks por visibilidade", str(diag.chunks_by_visibility))
    table.add_row(
        "Tamanho (mín / mediana / p95 / máx)",
        f"{diag.min_chars} / {diag.median_chars:.0f} / {diag.p95_chars} / {diag.max_chars} chars",
    )
    table.add_row(
        "Mermaid com descrição",
        f"{diag.mermaid_supported}/{diag.mermaid_total}",
    )
    table.add_row(
        "Imagens extraídas (sem alt-text)",
        f"{diag.images_total} ({diag.images_missing_alt} sem alt)",
    )
    console.print(table)


@app.command("sample")
def cmd_sample(
    n: Annotated[int, typer.Argument()] = 5,
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
) -> None:
    """Exibe N chunks aleatórios para inspeção manual de qualidade."""
    settings = get_settings()
    slug = project or settings.default_project
    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado.[/red]")
            raise typer.Exit(code=1)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, doc_title, heading_path, source_type, visibility, content
                FROM chunks
                WHERE project_id = %s
                ORDER BY random()
                LIMIT %s
                """,
                (proj.id, n),
            )
            rows = cur.fetchall()

    for cid, dtitle, hpath, stype, vis, content in rows:
        header = f"#{cid} [{vis}] ({stype}) {dtitle} > {hpath}"
        console.print(Panel(str(content), title=header))


@app.command("search")
def cmd_search(
    query: str,
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
    profile: Annotated[PromptProfile, typer.Option("--profile")] = "cliente",
    mode: Annotated[SearchMode, typer.Option("--mode")] = "hybrid",
    k: Annotated[int, typer.Option("--k")] = 5,
    explain: Annotated[bool, typer.Option("--explain")] = False,
) -> None:
    """Executa busca isolada (sem LLM) respeitando escopo de projeto e perfil."""
    settings = get_settings()
    slug = project or settings.default_project
    embedder = OllamaEmbedder(
        base_url=settings.ollama_url,
        model=settings.embed_model,
        expected_dim=settings.embed_dim,
    )

    t_emb0 = time.perf_counter()
    qvec = embedder.embed_one(query)
    t_emb = time.perf_counter() - t_emb0

    allowed: tuple[Visibility, ...] = (
        ("public",) if profile == "cliente" else ("public", "internal")
    )

    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado.[/red]")
            raise typer.Exit(code=1)
        filters = SearchFilters(project_id=proj.id, allowed_visibilities=allowed)
        t_sql0 = time.perf_counter()
        if mode == "vector":
            results = search_vector(conn, qvec, k, filters)
        elif mode == "lexical":
            results = search_lexical(conn, query, k, filters)
        else:
            w_sem, w_lex = default_rrf_weights(profile)
            results = search_hybrid(
                conn,
                query,
                qvec,
                n=settings.candidates,
                k=settings.rrf_k,
                top=k,
                filters=filters,
                w_sem=w_sem,
                w_lex=w_lex,
                max_per_doc=settings.max_chunks_per_doc,
            )
        t_sql = time.perf_counter() - t_sql0

    sc = should_short_circuit(
        results,
        min_cosine_sim=settings.min_cosine_sim,
        min_lexical_score=settings.min_lexical_score,
    )
    console.print(
        f"[cyan]Tempo embedding:[/cyan] {t_emb * 1000:.1f} ms | "
        f"[cyan]Tempo SQL:[/cyan] {t_sql * 1000:.1f} ms | "
        f"[cyan]Short-circuit:[/cyan] {'SIM (absteria)' if sc else 'NÃO'}"
    )

    for idx, ch in enumerate(results, start=1):
        title = f"[{idx}] {ch.doc_title} > {ch.heading_path} ({ch.doc_key}, {ch.visibility})"
        if explain:
            title += (
                f" | score={ch.score:.4f} cos={ch.cosine_sim:.3f} "
                f"rv={ch.rank_vector} rl={ch.rank_lexical}"
            )
        console.print(Panel(ch.effective_text()[:600], title=title))


@app.command("ask")
def cmd_ask(
    question: str,
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
    profile: Annotated[PromptProfile, typer.Option("--profile")] = "cliente",
    provider: Annotated[LLMProviderName | None, typer.Option("--provider")] = None,
    show_context: Annotated[bool, typer.Option("--show-context")] = False,
) -> None:
    """Executa o fluxo completo do RAG via terminal (busca -> short-circuit -> prompt -> stream)."""
    settings = get_settings()
    slug = project or settings.default_project
    embedder = OllamaEmbedder(
        base_url=settings.ollama_url,
        model=settings.embed_model,
        expected_dim=settings.embed_dim,
    )
    qvec = embedder.embed_one(question)
    allowed: tuple[Visibility, ...] = (
        ("public",) if profile == "cliente" else ("public", "internal")
    )
    w_sem, w_lex = default_rrf_weights(profile)

    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado.[/red]")
            raise typer.Exit(code=1)
        filters = SearchFilters(project_id=proj.id, allowed_visibilities=allowed)
        chunks = search_hybrid(
            conn,
            question,
            qvec,
            n=settings.candidates,
            k=settings.rrf_k,
            top=settings.top_k,
            filters=filters,
            w_sem=w_sem,
            w_lex=w_lex,
            max_per_doc=settings.max_chunks_per_doc,
        )
        g_key, g_model, _ = get_gemini_credentials_sync(
            conn,
            app_secret_key=settings.app_secret_key if settings.is_valid_fernet_key() else "",
            env_api_key=settings.gemini_api_key,
            env_model=settings.gemini_model,
        )

    if should_short_circuit(
        chunks,
        min_cosine_sim=settings.min_cosine_sim,
        min_lexical_score=settings.min_lexical_score,
    ):
        console.print(f"[yellow]{ABSTENTION_PHRASE}[/yellow] [dim](short-circuit)[/dim]")
        return

    built = build_prompt(
        project_name=proj.name,
        profile=profile,
        question=question,
        chunks=chunks,
    )
    if show_context:
        console.print(Panel(built.system, title="System Prompt"))
        console.print(Panel(built.user, title="User Prompt + Contexto"))

    llm, _, _ = build_llm_providers(
        settings,
        active_gemini_key=g_key,
        active_gemini_model=g_model,
        provider_override=provider,
    )

    async def _stream() -> str:
        acc: list[str] = []
        async for tok in llm.generate(built.system, built.user):
            console.print(tok, end="")
            acc.append(tok)
        console.print()
        return "".join(acc)

    raw_text = asyncio.run(_stream())
    processed = postprocess_answer(raw_text, built.included_chunks)
    console.print(
        f"\n[dim]Fontes citadas: {processed.used_numbers} | "
        f"Provedor: {llm.metrics.provider} ({llm.metrics.model}) | "
        f"TTFT: {(llm.metrics.ttft_s or 0) * 1000:.0f}ms | "
        f"Total: {(llm.metrics.total_s or 0) * 1000:.0f}ms[/dim]"
    )


@diagnose_app.command("corpus")
def cmd_diagnose_corpus(
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
) -> None:
    """Gera relatório de diagnóstico do corpus e salva em eval/results/."""
    settings = get_settings()
    slug = project or settings.default_project
    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado.[/red]")
            raise typer.Exit(code=1)
        diag = run_corpus_diagnostics(conn, project_id=proj.id, project_slug=slug)

    out_dir = settings.eval_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    today = time.strftime("%Y-%m-%d")
    report_path = out_dir / f"{today}-{slug}-corpus.md"
    md = (
        f"# Diagnóstico do Corpus — {proj.name} (`{slug}`)\n\n"
        f"- Documentos por tipo: `{diag.docs_by_type}`\n"
        f"- Documentos por visibilidade: `{diag.docs_by_visibility}`\n"
        f"- Documentos com 0/1 chunk: `{diag.zero_or_single_chunk_docs}`\n"
        f"- Total de chunks: **{diag.total_chunks}** (`{diag.chunks_by_visibility}`)\n"
        f"- Chunks sem `heading_path`: {diag.empty_heading_chunks}\n"
        f"- Tamanho (mín / mediana / p95 / máx): "
        f"{diag.min_chars} / {diag.median_chars:.0f} / {diag.p95_chars} / {diag.max_chars}\n"
        f"- Mermaid com descrição: {diag.mermaid_supported}/{diag.mermaid_total}\n"
        f"- Imagens extraídas: {diag.images_total} ({diag.images_missing_alt} sem alt-text)\n"
        f"- Grupos de chunks quase duplicados: {diag.duplicate_chunk_groups}\n"
    )
    report_path.write_text(md, encoding="utf-8")
    console.print(md)
    console.print(f"[green]✔ Relatório salvo em {report_path}[/green]")


@eval_app.command("retrieval")
def cmd_eval_retrieval(
    project: Annotated[str | None, typer.Option("--project", "-p")] = None,
    include_blind: Annotated[bool, typer.Option("--include-blind")] = False,
) -> None:
    """Avalia Recall@K, MRR, vazamento de visibilidade e short-circuit sobre questions.yaml."""
    settings = get_settings()
    slug = project or settings.default_project
    q_path = settings.eval_dir / slug / "questions.yaml"
    if not q_path.exists():
        console.print(f"[red]Arquivo {q_path} não encontrado.[/red]")
        raise typer.Exit(code=1)

    questions = load_eval_questions(q_path, include_blind=include_blind)
    embedder = OllamaEmbedder(
        base_url=settings.ollama_url,
        model=settings.embed_model,
        expected_dim=settings.embed_dim,
    )
    with connect_sync(settings.database_url) as conn:
        proj = get_project_by_slug(conn, slug)
        if proj is None:
            console.print(f"[red]Projeto '{slug}' não encontrado.[/red]")
            raise typer.Exit(code=1)
        metrics_by_mode = evaluate_retrieval(
            conn,
            project_id=proj.id,
            questions=questions,
            embedder=embedder,
            candidates=settings.candidates,
            rrf_k=settings.rrf_k,
            max_per_doc=settings.max_chunks_per_doc,
            min_cosine_sim=settings.min_cosine_sim,
            min_lexical_score=settings.min_lexical_score,
        )

    table = Table(title=f"Avaliação de Recuperação — {slug} ({len(questions)} perguntas)")
    table.add_column("Modo", style="bold")
    table.add_column("Recall@1", justify="right")
    table.add_column("Recall@3", justify="right")
    table.add_column("Recall@5", justify="right")
    table.add_column("Recall@10", justify="right")
    table.add_column("MRR", justify="right")
    table.add_column("Vazamento", justify="right")
    table.add_column("Falso SC", justify="right")

    for mode_name, m in metrics_by_mode.items():
        table.add_row(
            mode_name,
            f"{m.recall_at_1 * 100:.1f}%",
            f"{m.recall_at_3 * 100:.1f}%",
            f"{m.recall_at_5 * 100:.1f}%",
            f"{m.recall_at_10 * 100:.1f}%",
            f"{m.mrr:.3f}",
            str(m.visibility_leak_count),
            str(m.short_circuit_false_drops),
        )
    console.print(table)


@users_app.command("create-admin")
def cmd_create_admin(
    email: Annotated[str, typer.Option("--email")],
    name: Annotated[str, typer.Option("--name")] = "Administrador",
    password: Annotated[
        str | None,
        typer.Option("--password", prompt=True, hide_input=True, confirmation_prompt=True),
    ] = None,
) -> None:
    """Cria ou promove o usuário administrador inicial com senha bcrypt."""
    settings = get_settings()
    assert password is not None
    clean_email = normalize_email(email)
    pw_hash = hash_password(password)
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, name, password_hash, role, is_active)
                VALUES (%s, %s, %s, 'admin', true)
                ON CONFLICT (email) DO UPDATE
                  SET name = EXCLUDED.name,
                      password_hash = EXCLUDED.password_hash,
                      role = 'admin',
                      is_active = true,
                      updated_at = now()
                RETURNING id
                """,
                (clean_email, name.strip(), pw_hash),
            )
            row = cur.fetchone()
            assert row is not None
            uid = int(row[0])
        conn.commit()
    console.print(f"[green]✔ Admin configurado:[/green] {clean_email} (id={uid})")


@users_app.command("reset-password")
def cmd_reset_password(
    email: Annotated[str, typer.Option("--email")],
    password: Annotated[
        str | None,
        typer.Option("--password", prompt=True, hide_input=True, confirmation_prompt=True),
    ] = None,
) -> None:
    """Redefine senha de um usuário e revoga todas as suas sessões ativas."""
    settings = get_settings()
    assert password is not None
    clean_email = normalize_email(email)
    pw_hash = hash_password(password)
    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET password_hash = %s, updated_at = now()
                WHERE email = %s
                RETURNING id
                """,
                (pw_hash, clean_email),
            )
            row = cur.fetchone()
            if row is None:
                console.print(f"[red]Usuário '{clean_email}' não encontrado.[/red]")
                raise typer.Exit(code=1)
            uid = int(row[0])
        revoke_user_sessions_sync(conn, uid)
        conn.commit()
    console.print(f"[green]✔ Senha atualizada e sessões revogadas para {clean_email}.[/green]")


@projects_app.command("create")
def cmd_create_project(
    slug: Annotated[str, typer.Option("--slug")],
    name: Annotated[str, typer.Option("--name")],
    description: Annotated[str, typer.Option("--description")] = "",
) -> None:
    """Cria projeto no banco e inicializa subpastas em corpus/<slug>/."""
    settings = get_settings()
    with psycopg.connect(settings.database_url) as conn:
        proj = ensure_project(conn, slug=slug, name=name, description=description)
        conn.commit()
    proj_dir = Path(settings.corpus_dir) / slug
    for sub in ("docx", "md", "mermaid", "pdf"):
        (proj_dir / sub).mkdir(parents=True, exist_ok=True)
    console.print(f"[green]✔ Projeto criado:[/green] {proj.name} (`{proj.slug}`, id={proj.id})")


@app.command("serve")
def cmd_serve(
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port")] = 8000,
    reload: Annotated[bool, typer.Option("--reload")] = False,
) -> None:
    """Inicia o servidor HTTP FastAPI."""
    uvicorn.run(
        "rag.api.app:build_production_app",
        factory=True,
        host=host,
        port=port,
        reload=reload,
    )
