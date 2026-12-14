"""Testes de contrato OpenAPI e contextualização de histórico multi-turno."""

from rag.api.app import create_app
from rag.prompt import ConversationTurn, build_prompt, contextualize_search_query
from rag.store import RetrievedChunk


def test_openapi_contract_exposes_expected_endpoints() -> None:
    app = create_app()
    schema = app.openapi()
    paths = set(schema.get("paths", {}).keys())

    expected_routes = {
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/me",
        "/api/auth/change-password",
        "/api/chat",
        "/api/chunks/{chunk_id}",
        "/api/media/{project_slug}/{media_path}",
        "/api/feedback",
        "/api/projects",
        "/api/projects/{slug}",
        "/api/projects/{slug}/documents",
        "/api/projects/{slug}/source",
        "/api/projects/{slug}/source/test",
        "/api/projects/{slug}/reindex",
        "/api/projects/{slug}/reindex/status",
        "/api/users",
        "/api/users/{target_id}",
        "/api/admin/settings/gemini",
        "/api/admin/settings/gemini/test",
        "/api/admin/audit-logs",
        "/api/analytics/overview",
        "/api/analytics/wordcloud",
        "/api/analytics/question-segments",
        "/api/analytics/timeseries",
        "/api/analytics/top-documents",
        "/api/analytics/queries",
        "/api/analytics/export-eval",
        "/api/health",
    }
    missing = expected_routes - paths
    assert not missing, f"Rotas ausentes no contrato OpenAPI: {missing}"


def test_multi_turn_history_contextualization() -> None:
    history = [
        ConversationTurn(role="user", content="Como faço para cadastrar um novo cliente?"),
        ConversationTurn(role="assistant", content="Acesse Menu Cadastros > Clientes > Novo [1]."),
    ]
    enriched = contextualize_search_query("E para bloquear?", history)
    assert "cadastrar um novo cliente" in enriched
    assert "E para bloquear?" in enriched

    standalone = contextualize_search_query(
        "Qual é o procedimento completo para emitir nota fiscal eletrônica em lote no módulo?",
        history,
    )
    assert standalone.startswith("Qual é o procedimento completo")

    short_standalone = contextualize_search_query(
        "Qual o fluxo de cadastro de agentes?",
        history,
    )
    assert short_standalone == "Qual o fluxo de cadastro de agentes?"

    chunk = RetrievedChunk(
        id=1,
        project_id=1,
        document_id=1,
        doc_key="clientes",
        doc_title="Clientes",
        ordinal=0,
        heading_path="Bloqueio",
        source_type="md",
        visibility="public",
        content="Altere Status para Bloqueado.",
    )
    built = build_prompt(
        project_name="ERP",
        profile="cliente",
        question="E para bloquear?",
        chunks=[chunk],
        history=history,
    )
    assert "HISTÓRICO RECENTE DA CONVERSA:" in built.user
    assert "Como faço para cadastrar um novo cliente?" in built.user
