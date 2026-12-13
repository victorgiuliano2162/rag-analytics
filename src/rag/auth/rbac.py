"""Regras puras de autorização (RBAC) para as roles admin, suporte e cliente."""

from dataclasses import dataclass
from typing import Literal

from rag.store import PromptProfile, Visibility

UserRole = Literal["admin", "suporte", "cliente"]
VALID_ROLES: tuple[UserRole, ...] = ("admin", "suporte", "cliente")


class PermissionDeniedError(PermissionError):
    """Ação não permitida para a role ou escopo de projeto do usuário."""


@dataclass(slots=True)
class AuthenticatedUser:
    """Usuário autenticado associado à sessão atual."""

    id: int
    email: str
    name: str
    role: UserRole
    is_active: bool


def parse_role(raw: str) -> UserRole:
    """Converte string validada em UserRole."""
    cleaned = raw.strip().lower()
    if cleaned == "admin":
        return "admin"
    if cleaned == "suporte":
        return "suporte"
    if cleaned == "cliente":
        return "cliente"
    raise ValueError(f"Role inválida: {raw}")


def can_access_all_projects(role: UserRole) -> bool:
    """Admin e Suporte enxergam todos os projetos."""
    return role in ("admin", "suporte")


def can_manage_projects(role: UserRole) -> bool:
    """Admin e Suporte podem criar/editar projetos e disparar reindexação."""
    return role in ("admin", "suporte")


def can_delete_projects(role: UserRole) -> bool:
    """Apenas Admin pode excluir/arquivar projetos."""
    return role == "admin"


def can_rotate_secrets(role: UserRole) -> bool:
    """Apenas Admin pode rotacionar chaves de API do Gemini e credenciais de nuvem."""
    return role == "admin"


def can_access_analytics(role: UserRole) -> bool:
    """Admin e Suporte acessam a Dashboard de Analytics."""
    return role in ("admin", "suporte")


def can_manage_user(
    actor_role: UserRole,
    *,
    target_current_role: UserRole | None,
    target_new_role: UserRole,
) -> bool:
    """Verifica se actor_role pode criar ou editar um usuário com as roles informadas."""
    if actor_role == "admin":
        return True
    if actor_role == "suporte":
        if target_current_role is not None and target_current_role != "cliente":
            return False
        return target_new_role == "cliente"
    return False


def resolve_rag_context(
    role: UserRole,
    requested_profile: PromptProfile | None = None,
) -> tuple[PromptProfile, tuple[Visibility, ...]]:
    """Determina o perfil de prompt efetivo e visibilidades permitidas sem confiar no cliente."""
    if role == "cliente":
        return ("cliente", ("public",))
    if requested_profile == "cliente":
        return ("cliente", ("public",))
    return ("suporte", ("public", "internal"))
