"""Modelos Pydantic de entrada e saída da API HTTP (alimentam OpenAPI e tipos do Vue)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from rag.auth.rbac import UserRole
from rag.ingest.sources import SourceKind
from rag.store import PromptProfile, Visibility


class LoginRequest(BaseModel):
    """Payload de login."""

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordRequest(BaseModel):
    """Troca da própria senha."""

    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=72)


class ProjectOut(BaseModel):
    """Resumo de projeto autorizado para o usuário."""

    id: int
    slug: str
    name: str
    description: str
    is_active: bool
    source_kind: SourceKind = "local"
    public_docs_count: int = 0
    internal_docs_count: int = 0
    last_ingested_at: datetime | None = None


class UserMeOut(BaseModel):
    """Dados do usuário autenticado e projetos liberados."""

    id: int
    email: str
    name: str
    role: UserRole
    projects: list[ProjectOut]


class ProjectCreateRequest(BaseModel):
    """Criação de novo projeto."""

    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)


class ProjectUpdateRequest(BaseModel):
    """Atualização de metadados do projeto."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class DocumentOut(BaseModel):
    """Documento indexado em um projeto."""

    id: int
    doc_key: str
    title: str
    source_path: str
    source_type: str
    visibility: Visibility
    chunk_count: int
    ingested_at: datetime


class ChunkDetailOut(BaseModel):
    """Trecho completo retornado em GET /api/chunks/{id}."""

    id: int
    project_slug: str
    doc_key: str
    doc_title: str
    ordinal: int
    heading_path: str
    source_type: str
    visibility: Visibility
    content: str
    metadata: dict[str, Any]


class ChatFiltersIn(BaseModel):
    """Filtros opcionais enviados junto da pergunta."""

    source_types: list[str] | None = None
    doc_keys: list[str] | None = None


class ChatMessageHistoryIn(BaseModel):
    """Mensagem anterior da conversa (reservado para evolução multi-turno)."""

    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


def _empty_chat_history() -> list[ChatMessageHistoryIn]:
    return []


class ChatRequest(BaseModel):
    """Contrato de entrada de POST /api/chat."""

    project_slug: str = Field(min_length=2, max_length=64)
    question: str = Field(min_length=2, max_length=1000)
    prompt_profile: PromptProfile | None = None
    history: list[ChatMessageHistoryIn] = Field(
        default_factory=_empty_chat_history,
        max_length=10,
    )
    filters: ChatFiltersIn | None = None


class FeedbackRequest(BaseModel):
    """Avaliação da resposta pelo usuário."""

    query_id: int
    feedback: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=500)


class UserOut(BaseModel):
    """Usuário listado nas telas de gestão."""

    id: int
    email: str
    name: str
    role: UserRole
    is_active: bool
    project_slugs: list[str]
    created_at: datetime
    last_login_at: datetime | None = None


class UserCreateRequest(BaseModel):
    """Criação de usuário por Admin ou Suporte."""

    email: str = Field(min_length=5, max_length=254)
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=72)
    role: UserRole = "cliente"
    project_slugs: list[str] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    """Atualização de usuário por Admin ou Suporte."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=10, max_length=72)
    role: UserRole | None = None
    is_active: bool | None = None
    project_slugs: list[str] | None = None


class GeminiSettingsOut(BaseModel):
    """Status mascarado da chave Gemini."""

    configured: bool
    source: Literal["db", "env", "none"]
    key_hint: str
    model: str
    updated_at: datetime | None = None
    updated_by_email: str | None = None


class GeminiKeyTestRequest(BaseModel):
    """Teste de conectividade de uma chave Gemini candidata."""

    api_key: str = Field(min_length=8, max_length=256)
    model: str = Field(min_length=2, max_length=100)


class GeminiKeyRotateRequest(BaseModel):
    """Rotação da chave Gemini com validação opcional."""

    api_key: str = Field(min_length=8, max_length=256)
    model: str = Field(min_length=2, max_length=100)
    validate_before_save: bool = True


class GeminiModelsRequest(BaseModel):
    """Solicitação de listagem de modelos disponíveis para uma chave (ou chave salva)."""

    api_key: str | None = Field(default=None, max_length=256)


class GeminiModelItem(BaseModel):
    """Modelo Gemini disponível para geração."""

    id: str
    display_name: str


class GeminiModelsOut(BaseModel):
    """Lista de modelos Gemini retornada pela API do Google."""

    ok: bool
    models: list[GeminiModelItem]
    message: str = ""


class ConnectionTestOut(BaseModel):
    """Resultado de teste de chave ou de conexão com storage."""

    ok: bool
    message: str


class ProjectSourceOut(BaseModel):
    """Origem configurada dos documentos do projeto (sem segredos)."""

    project_slug: str
    source_kind: SourceKind
    source_config: dict[str, Any]
    credentials_configured: bool
    credentials_hint: str
    updated_at: datetime | None = None
    updated_by_email: str | None = None


class ProjectSourceUpdateRequest(BaseModel):
    """Configuração ou teste de origem local/nuvem dos documentos."""

    source_kind: SourceKind
    source_config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] | None = None


class ReindexStatusOut(BaseModel):
    """Estado da tarefa de reindexação em segundo plano."""

    project_slug: str
    status: Literal["idle", "running", "completed", "failed"]
    started_at: datetime | None = None
    finished_at: datetime | None = None
    ingested_docs: int = 0
    total_chunks: int = 0
    error: str | None = None


class AuditLogOut(BaseModel):
    """Evento de auditoria administrativa."""

    id: int
    created_at: datetime
    actor_email: str | None
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any]
