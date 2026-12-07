from functools import lru_cache
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    secret_key: str = Field(default="", repr=False)
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    cors_origins: str = "http://localhost:5173"

    database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3:latest"
    ollama_embed_model: str = "all-minilm:latest"
    ollama_timeout_seconds: float = 300

    gemini_api_key: Optional[str] = Field(default=None, repr=False)
    gemini_chat_model: str = ""
    gemini_embed_model: str = ""
    gemini_timeout_seconds: float = 60

    default_llm_provider: str = "ollama"
    default_embed_provider: str = "ollama"
    llm_fallback_provider: str = ""
    embedding_dim: int = 384

    langsmith_tracing: bool = False
    langsmith_api_key: Optional[str] = Field(default=None, repr=False)
    langsmith_project: str = "omnimind-ai"

    otel_enabled: bool = True
    otel_exporter_otlp_endpoint: str = ""

    web_search_enabled: bool = True
    search_max_results: int = 5
    search_region: str = "wt-wt"
    search_timelimit: str = "w"

    max_upload_mb: int = 15
    rate_limit_per_minute: int = 60
    max_agents_per_request: int = 3
    agent_timeout_seconds: float = 240

    general_first: bool = True

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_required(self) -> None:
        if len(self.secret_key) < 32 or self.secret_key.startswith("CHANGE_ME"):
            raise RuntimeError("SECRET_KEY must be set to a random string of 32+ characters in .env")
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not set in .env")


@lru_cache
def get_settings() -> Settings:
    return Settings()