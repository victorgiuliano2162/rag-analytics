"""Contrato comum, métricas e exceções padronizadas para provedores de LLM."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


class LLMError(RuntimeError):
    """Erro base de geração de LLM com código estável para API/SSE."""

    code: str = "internal"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class LLMRateLimitError(LLMError):
    """Cota ou limite de taxa (429) atingido."""

    code = "llm_rate_limited"


class LLMAuthError(LLMError):
    """Chave de API ausente, inválida ou sem permissão (401/403)."""

    code = "llm_auth_failed"


class LLMBlockedError(LLMError):
    """Resposta bloqueada por filtro de segurança ou vazia."""

    code = "llm_blocked"


class LLMUnavailableError(LLMError):
    """Serviço de LLM inacessível ou ocupado."""

    code = "llm_unavailable"


@dataclass(slots=True)
class GenMetrics:
    """Métricas coletadas na última geração."""

    provider: str = ""
    model: str = ""
    ttft_s: float | None = None
    total_s: float | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None


class LLM(Protocol):
    """Protocolo assíncrono de streaming comum a Gemini, Ollama e AutoFallback."""

    name: str
    model: str
    metrics: GenMetrics

    def generate(self, system: str, user: str) -> AsyncIterator[str]:
        """Gera tokens em streaming para o par (system, user)."""
        ...
