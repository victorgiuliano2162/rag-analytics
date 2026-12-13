"""Cliente HTTP para geração de embeddings via Ollama (/api/embed)."""

from collections.abc import Sequence
from typing import Any, cast

import httpx
import numpy as np
from numpy.typing import NDArray

from rag._typing import as_obj_list, as_str_dict


class EmbeddingError(RuntimeError):
    """Erro ao consultar o servidor de embeddings."""


class OllamaEmbedder:
    """Gera vetores densos (bge-m3, 1024 dimensões) em lotes via Ollama."""

    def __init__(
        self,
        base_url: str,
        model: str = "bge-m3",
        expected_dim: int = 1024,
        batch_size: int = 24,
        timeout: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.expected_dim = expected_dim
        self.batch_size = batch_size
        self.timeout = timeout

    def _to_vec(self, raw_vec: Any) -> NDArray[np.float32]:
        arr = cast(NDArray[np.float32], np.asarray(raw_vec, dtype=np.float32))
        shape: tuple[int, ...] = arr.shape
        if shape != (self.expected_dim,):
            raise EmbeddingError(
                f"Dimensão inválida: esperado {self.expected_dim}, obtido {shape}"
            )
        return arr

    def embed_texts(self, texts: Sequence[str]) -> list[NDArray[np.float32]]:
        """Gera embeddings síncronos em lotes para ingestão e CLI."""
        if not texts:
            return []
        results: list[NDArray[np.float32]] = []
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            for start in range(0, len(texts), self.batch_size):
                batch = list(texts[start : start + self.batch_size])
                try:
                    resp = client.post(
                        "/api/embed",
                        json={"model": self.model, "input": batch},
                    )
                    resp.raise_for_status()
                except httpx.HTTPError as exc:
                    raise EmbeddingError(
                        f"Falha ao gerar embeddings no Ollama: {exc}"
                    ) from exc
                data = as_str_dict(resp.json())
                raw_vectors = as_obj_list(data.get("embeddings"))
                if len(raw_vectors) != len(batch):
                    raise EmbeddingError("Resposta inesperada de /api/embed do Ollama.")
                for vec in raw_vectors:
                    results.append(self._to_vec(vec))
        return results

    def embed_one(self, text: str) -> NDArray[np.float32]:
        """Gera embedding síncrono para um único texto."""
        return self.embed_texts([text])[0]

    async def aembed_one(
        self,
        text: str,
        client: httpx.AsyncClient | None = None,
    ) -> NDArray[np.float32]:
        """Gera embedding assíncrono para consulta online na API."""
        owns_client = client is None
        http = client or httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout)
        try:
            url = f"{self.base_url}/api/embed" if client is not None else "/api/embed"
            resp = await http.post(url, json={"model": self.model, "input": [text]})
            resp.raise_for_status()
            data = as_str_dict(resp.json())
            raw_vectors = as_obj_list(data.get("embeddings"))
            if not raw_vectors:
                raise EmbeddingError("Resposta vazia de /api/embed do Ollama.")
            return self._to_vec(raw_vectors[0])
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Falha ao gerar embedding no Ollama: {exc}") from exc
        finally:
            if owns_client:
                await http.aclose()
