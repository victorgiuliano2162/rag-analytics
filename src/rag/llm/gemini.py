"""Provedor principal Gemini (free tier) com limitador de taxa, retries e hot-reload de chave."""

import asyncio
import random
import time
from collections.abc import AsyncIterator

from google import genai
from google.genai import types

from rag.llm.base import (
    GenMetrics,
    LLMAuthError,
    LLMBlockedError,
    LLMError,
    LLMRateLimitError,
    LLMUnavailableError,
)


def _classify_genai_exception(exc: Exception) -> LLMError:
    msg = str(exc)
    lower = msg.lower()
    if "429" in lower or "resource_exhausted" in lower or "quota" in lower or "rate" in lower:
        if "day" in lower or "daily" in lower or "perday" in lower:
            return LLMRateLimitError("Cota diária do Gemini esgotada.")
        return LLMRateLimitError("Limite de requisições do Gemini atingido (429).")
    if (
        "401" in lower
        or "403" in lower
        or "api_key_invalid" in lower
        or "api key not valid" in lower
        or "permission_denied" in lower
        or "unauthenticated" in lower
    ):
        return LLMAuthError("Chave de API do Gemini inválida ou sem permissão.")
    if any(code in lower for code in ("500", "502", "503", "504", "unavailable", "connect")):
        return LLMUnavailableError(f"Serviço Gemini temporariamente indisponível: {msg}")
    return LLMError(f"Erro na chamada ao Gemini: {msg}")


async def validate_gemini_api_key(
    api_key: str, model: str, timeout_s: float = 15.0
) -> tuple[bool, str]:
    """Faz uma chamada mínima para validar uma chave candidata antes de rotacioná-la."""
    clean_key = api_key.strip()
    if not clean_key:
        return (False, "Chave de API vazia.")
    try:
        client = genai.Client(api_key=clean_key)
        coro = client.aio.models.generate_content(  # type: ignore[reportUnknownMemberType]
            model=model,
            contents="Responda apenas: OK",
            config=types.GenerateContentConfig(max_output_tokens=8, temperature=0.0),
        )
        resp = await asyncio.wait_for(coro, timeout=timeout_s)
        if resp and (resp.text or resp.candidates):
            return (True, f"Chave válida e testada com o modelo '{model}'.")
        return (False, "A API respondeu sem conteúdo válido.")
    except TimeoutError:
        return (False, "Tempo esgotado ao validar a chave na API do Gemini.")
    except Exception as exc:
        classified = _classify_genai_exception(exc)
        return (False, str(classified))


async def list_gemini_models(
    api_key: str, timeout_s: float = 15.0
) -> tuple[bool, list[tuple[str, str]], str]:
    """Lista modelos Gemini compatíveis com generateContent disponíveis para a chave informada."""
    clean_key = api_key.strip()
    if not clean_key:
        return (False, [], "Chave de API vazia.")

    async def _fetch() -> list[tuple[str, str]]:
        client = genai.Client(api_key=clean_key)
        pager = await client.aio.models.list()  # type: ignore[reportUnknownMemberType]
        items: list[tuple[str, str]] = []
        seen: set[str] = set()
        async for m in pager:
            raw_name = str(getattr(m, "name", "") or "")
            actions = list(getattr(m, "supported_actions", None) or [])
            if "gemini" not in raw_name.lower() or "generateContent" not in actions:
                continue
            model_id = raw_name.removeprefix("models/")
            if model_id.endswith("-image") or "nano-banana" in model_id:
                continue
            if model_id in seen:
                continue
            seen.add(model_id)
            display = str(getattr(m, "display_name", "") or model_id)
            items.append((model_id, display))
        return items

    try:
        models = await asyncio.wait_for(_fetch(), timeout=timeout_s)
        if not models:
            return (False, [], "Nenhum modelo compatível encontrado para esta chave.")
        return (True, models, f"{len(models)} modelos carregados.")
    except TimeoutError:
        return (False, [], "Tempo esgotado ao consultar modelos na API do Gemini.")
    except Exception as exc:
        classified = _classify_genai_exception(exc)
        return (False, [], str(classified))


class GeminiLLM:
    """Implementação do provedor Gemini com rate-limiting local e recarregamento atômico."""

    name: str = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        rpm: int = 10,
        max_retries: int = 3,
    ) -> None:
        self._api_key = api_key.strip()
        self.model = model
        self._client: genai.Client | None = (
            genai.Client(api_key=self._api_key) if self._api_key else None
        )
        self._reload_lock = asyncio.Lock()
        self._rate_lock = asyncio.Lock()
        self._min_interval_s = 60.0 / float(max(rpm, 1))
        self._last_call_ts = 0.0
        self._max_retries = max_retries
        self.metrics = GenMetrics(provider="gemini", model=model)

    def is_configured(self) -> bool:
        """Indica se há chave configurada."""
        return self._client is not None and bool(self._api_key)

    async def reload(self, api_key: str, model: str | None = None) -> None:
        """Substitui chave e modelo em memória sem reiniciar o servidor."""
        async with self._reload_lock:
            self._api_key = api_key.strip()
            self._client = genai.Client(api_key=self._api_key) if self._api_key else None
            if model and model.strip():
                self.model = model.strip()

    async def _acquire_rate_slot(self) -> None:
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_call_ts
            if elapsed < self._min_interval_s and self._last_call_ts > 0.0:
                await asyncio.sleep(self._min_interval_s - elapsed)
            self._last_call_ts = time.monotonic()

    async def generate(self, system: str, user: str) -> AsyncIterator[str]:
        """Gera tokens em streaming tratando rate-limit antes do primeiro token."""
        client = self._client
        model = self.model
        if client is None:
            raise LLMAuthError(
                "Chave do Gemini não configurada. Configure nas Configurações ou no .env."
            )

        self.metrics = GenMetrics(provider="gemini", model=model)
        t0 = time.perf_counter()

        stream = None
        last_err: LLMError | None = None
        for attempt in range(self._max_retries + 1):
            await self._acquire_rate_slot()
            try:
                stream = await client.aio.models.generate_content_stream(  # type: ignore[reportUnknownMemberType]
                    model=model,
                    contents=user,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        temperature=0.0,
                    ),
                )
                break
            except Exception as exc:
                err = _classify_genai_exception(exc)
                last_err = err
                is_daily = isinstance(err, LLMRateLimitError) and "diária" in str(err).lower()
                retryable = (
                    isinstance(err, (LLMRateLimitError, LLMUnavailableError)) and not is_daily
                )
                if not retryable or attempt >= self._max_retries:
                    raise err from exc
                backoff = (2**attempt) * 1.2 + random.uniform(0.1, 0.6)
                await asyncio.sleep(backoff)

        if stream is None:
            raise last_err or LLMUnavailableError("Não foi possível abrir stream com o Gemini.")

        emitted_any = False
        try:
            async for chunk in stream:
                piece = chunk.text or ""
                if piece:
                    if not emitted_any:
                        self.metrics.ttft_s = time.perf_counter() - t0
                        emitted_any = True
                    yield piece
                usage = getattr(chunk, "usage_metadata", None)
                if usage is not None:
                    p_tok = getattr(usage, "prompt_token_count", None)
                    o_tok = getattr(usage, "candidates_token_count", None)
                    if isinstance(p_tok, int):
                        self.metrics.prompt_tokens = p_tok
                    if isinstance(o_tok, int):
                        self.metrics.output_tokens = o_tok
        except Exception as exc:
            raise _classify_genai_exception(exc) from exc

        self.metrics.total_s = time.perf_counter() - t0
        if not emitted_any:
            raise LLMBlockedError(
                "O Gemini retornou resposta vazia ou bloqueada pelos filtros de segurança."
            )
