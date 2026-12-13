"""Configurações centrais carregadas via variáveis de ambiente (.env)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProviderName = Literal["gemini", "ollama", "auto"]


class Settings(BaseSettings):
    """Configurações tipadas da plataforma RAG."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql://rag:rag@127.0.0.1:5432/rag"
    ollama_url: str = "http://127.0.0.1:11434"
    embed_model: str = "bge-m3"
    embed_dim: int = 1024

    llm_provider: LLMProviderName = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_rpm: int = Field(default=10, ge=1)

    ollama_llm_model: str = "gemma3:4b"
    ollama_num_ctx: int = 4096

    app_secret_key: str = ""
    session_ttl_hours: int = Field(default=24, ge=1)
    cookie_secure: bool = False
    cookie_name: str = "rag_session"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    corpus_dir: Path = Path("./corpus")
    build_dir: Path = Path("./build")
    migrations_dir: Path = Path("./migrations")
    eval_dir: Path = Path("./eval")
    default_project: str = "projeto-principal"

    candidates: int = Field(default=20, ge=1)
    rrf_k: int = Field(default=60, ge=1)
    top_k: int = Field(default=5, ge=1)
    max_chunks_per_doc: int = Field(default=3, ge=1)
    min_cosine_sim: float = Field(default=0.35, ge=0.0, le=1.0)
    min_lexical_score: float = Field(default=0.05, ge=0.0)

    def cors_origin_list(self) -> list[str]:
        """Retorna lista limpa de origens permitidas no CORS."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def is_valid_fernet_key(self) -> bool:
        """Verifica se APP_SECRET_KEY é uma chave Fernet válida."""
        if not self.app_secret_key:
            return False
        try:
            Fernet(self.app_secret_key.encode("utf-8"))
            return True
        except Exception:
            return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna instância singleton de Settings."""
    return Settings()
