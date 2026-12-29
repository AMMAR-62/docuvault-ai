"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for DocuVault AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocuVault AI"
    app_env: str = "development"
    demo_mode: bool = True

    # Database (Neon PostgreSQL or local SQLite for zero-config demo)
    database_url: str = "sqlite+aiosqlite:///./docuvault.db"

    # Qdrant Vector Store
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_collection: str = "docuvault_chunks"
    qdrant_local_path: str = ":memory:"

    # Gemini API
    gemini_api_key: str = ""
    gemini_vision_model: str = "gemini-2.5-flash"
    gemini_chat_model: str = "gemini-2.5-flash"
    gemini_embed_model: str = "gemini-embedding-001"
    embedding_dim: int = 768

    # Cohere Rerank
    cohere_api_key: str = ""
    cohere_rerank_model: str = "rerank-v3.5"

    # CORS
    cors_origins: List[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def has_live_gemini(self) -> bool:
        return bool(self.gemini_api_key) and not self.demo_mode

    @property
    def has_live_cohere(self) -> bool:
        return bool(self.cohere_api_key) and not self.demo_mode


@lru_cache
def get_settings() -> Settings:
    return Settings()
