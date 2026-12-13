"""Fábrica de provedores LLM e wrapper de fallback automático (Gemini -> Ollama)."""

from collections.abc import AsyncIterator

from rag.llm.base import LLM, GenMetrics, LLMAuthError, LLMRateLimitError, LLMUnavailableError
from rag.llm.gemini import GeminiLLM
from rag.llm.ollama import OllamaLLM
from rag.settings import LLMProviderName, Settings


class AutoFallbackLLM:
    """Tenta Gemini primeiro e cai para Ollama apenas antes do primeiro token ser emitido."""

    name: str = "auto"

    def __init__(self, primary: GeminiLLM, fallback: OllamaLLM) -> None:
        self.primary = primary
        self.fallback = fallback
        self.model = primary.model
        self.metrics = GenMetrics(provider="gemini", model=primary.model)

    async def generate(self, system: str, user: str) -> AsyncIterator[str]:
        """Executa fallback seguro antes do primeiro token em caso de cota/indisponibilidade."""
        emitted = False
        try:
            async for tok in self.primary.generate(system, user):
                emitted = True
                yield tok
            self.metrics = self.primary.metrics
            self.model = self.primary.model
            return
        except (LLMRateLimitError, LLMUnavailableError, LLMAuthError):
            if emitted:
                raise

        async for tok in self.fallback.generate(system, user):
            yield tok
        self.metrics = self.fallback.metrics
        self.model = self.fallback.model


def build_llm_providers(
    settings: Settings,
    *,
    active_gemini_key: str | None = None,
    active_gemini_model: str | None = None,
    provider_override: LLMProviderName | None = None,
) -> tuple[LLM, GeminiLLM, OllamaLLM]:
    """Constrói instâncias do Gemini, Ollama e o provedor selecionado conforme configuração."""
    g_key = active_gemini_key if active_gemini_key is not None else settings.gemini_api_key
    g_model = active_gemini_model or settings.gemini_model
    gemini = GeminiLLM(
        api_key=g_key,
        model=g_model,
        rpm=settings.gemini_rpm,
    )
    ollama = OllamaLLM(
        base_url=settings.ollama_url,
        model=settings.ollama_llm_model,
        num_ctx=settings.ollama_num_ctx,
    )
    chosen = provider_override or settings.llm_provider
    if chosen == "gemini":
        return (gemini, gemini, ollama)
    if chosen == "ollama":
        return (ollama, gemini, ollama)
    return (AutoFallbackLLM(primary=gemini, fallback=ollama), gemini, ollama)
