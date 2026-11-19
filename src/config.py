"""Application configuration using Pydantic Settings."""

from __future__ import annotations

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google Gemini API & Role-Based Models
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_fast_model: str = Field(
        default="gemini-4-hydrogen",
        alias="GEMINI_FAST_MODEL",
        description="Fast Gemini model for tool routing, SQL/Python generation, and quick Q&A (e.g. gemini-4-hydrogen or gemini-2.5-flash).",
    )
    gemini_pro_model: str = Field(
        default="gemini-4-neon",
        alias="GEMINI_PRO_MODEL",
        description="Pro Gemini model for Star Schema design, Data Dictionary descriptions, and EDA insight synthesis (e.g. gemini-4-neon or gemini-2.5-pro).",
    )
    gemini_fallback_models: str = Field(
        default="gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash",
        alias="GEMINI_FALLBACK_MODELS",
        description="Comma-separated fallback Gemini models used automatically when primary model returns 503 UNAVAILABLE or 429.",
    )
    gemini_embedding_model: str = Field(
        default="models/text-embedding-004",
        alias="GEMINI_EMBEDDING_MODEL",
    )
    llm_temperature: float = Field(default=0.1, alias="LLM_TEMPERATURE")

    # Daily morning scheduler
    morning_schedule_time: str = Field(default="07:00", alias="MORNING_SCHEDULE_TIME")
    timezone: str = Field(default="Asia/Ho_Chi_Minh", alias="TIMEZONE")
    morning_sources_file: str = Field(default="data/morning_sources.json", alias="MORNING_SOURCES_FILE")

    # External Data Connectors (PostgreSQL, SQL Server, Google Sheets)
    postgres_url: str = Field(default="", alias="POSTGRES_URL")
    sqlserver_url: str = Field(default="", alias="SQLSERVER_URL")
    google_service_account_file: str = Field(default="", alias="GOOGLE_SERVICE_ACCOUNT_FILE")

    # Directories (relative to PROJECT_ROOT unless absolute)
    inbox_dir: str = Field(default="data/inbox", alias="INBOX_DIR")
    processed_dir: str = Field(default="data/processed", alias="PROCESSED_DIR")
    output_dir: str = Field(default="data/outputs", alias="OUTPUT_DIR")
    knowledge_base_dir: str = Field(default="knowledge_base", alias="KNOWLEDGE_BASE_DIR")
    vectorstore_dir: str = Field(default="data/vectorstore", alias="VECTORSTORE_DIR")
    memory_dir: str = Field(default="data/memory", alias="MEMORY_DIR")

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()

    @property
    def inbox_path(self) -> Path:
        return self.resolve_path(self.inbox_dir)

    @property
    def processed_path(self) -> Path:
        return self.resolve_path(self.processed_dir)

    @property
    def output_path(self) -> Path:
        return self.resolve_path(self.output_dir)

    @property
    def knowledge_base_path(self) -> Path:
        return self.resolve_path(self.knowledge_base_dir)

    @property
    def vectorstore_path(self) -> Path:
        return self.resolve_path(self.vectorstore_dir)

    @property
    def memory_path(self) -> Path:
        return self.resolve_path(self.memory_dir)

    @property
    def morning_sources_path(self) -> Path:
        return self.resolve_path(self.morning_sources_file)

    @property
    def fallback_model_list(self) -> list[str]:
        return [m.strip() for m in (self.gemini_fallback_models or "").split(",") if m.strip()]

    def ensure_directories(self) -> None:
        for path in [
            self.inbox_path,
            self.processed_path,
            self.output_path,
            self.knowledge_base_path,
            self.vectorstore_path,
            self.memory_path,
        ]:
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_directories()
