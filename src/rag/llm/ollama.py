"""Provedor opcional Ollama local em CPU (contingência offline)."""

import asyncio
import json
import time
from collections.abc import AsyncIterator

import httpx

from rag._typing import as_str_dict
from rag.llm.base import GenMetrics, LLMUnavailableError


class OllamaLLM:
    """Cliente de streaming para POST /api/chat do Ollama."""

    name: str = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        num_ctx: int = 4096,
        temperature: float = 0.2,
        keep_alive: str = "30m",
        timeout_s: float = 300.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.keep_alive = keep_alive
        self.timeout_s = timeout_s
        self._cpu_semaphore = asyncio.Semaphore(1)
        self.metrics = GenMetrics(provider="ollama", model=model)

    async def generate(self, system: str, user: str) -> AsyncIterator[str]:
        """Gera resposta em streaming mantendo 1 geração por vez em CPU."""
        if self._cpu_semaphore.locked():
            raise LLMUnavailableError("Servidor local ocupado com outra geração em CPU.")

        async with self._cpu_semaphore:
            self.metrics = GenMetrics(provider="ollama", model=self.model)
            t0 = time.perf_counter()
            payload = {
                "model": self.model,
                "stream": True,
                "keep_alive": self.keep_alive,
                "think": False,
                "options": {
                    "num_ctx": self.num_ctx,
                    "temperature": self.temperature,
                },
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
            emitted = False
            try:
                async with (
                    httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_s) as client,
                    client.stream("POST", "/api/chat", json=payload) as resp,
                ):
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        data = as_str_dict(json.loads(line))
                        msg = as_str_dict(data.get("message"))
                        piece = str(msg.get("content") or "")
                        if piece:
                            if not emitted:
                                self.metrics.ttft_s = time.perf_counter() - t0
                                emitted = True
                            yield piece
                        if data.get("done"):
                            p_cnt = data.get("prompt_eval_count")
                            o_cnt = data.get("eval_count")
                            if isinstance(p_cnt, int):
                                self.metrics.prompt_tokens = p_cnt
                            if isinstance(o_cnt, int):
                                self.metrics.output_tokens = o_cnt
            except httpx.HTTPError as exc:
                raise LLMUnavailableError(f"Ollama indisponível para geração: {exc}") from exc

            self.metrics.total_s = time.perf_counter() - t0
