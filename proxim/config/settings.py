"""
Application Settings

All environment variables for the Proxim platform.
Uses Pydantic Settings for type-safe configuration with .env file support.

Copy config/.env.example to config/.env and fill in all values before running.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="config/.env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # LLM APIs
    # ------------------------------------------------------------------
    openai_api_key: str = Field(..., description="OpenAI API key (GPT-4o, embeddings)")
    anthropic_api_key: str = Field(..., description="Anthropic API key (Claude 3.5 Sonnet)")
    openai_model_primary: str = Field(default="gpt-4o")
    openai_model_fast: str = Field(default="gpt-4o-mini")
    anthropic_model: str = Field(default="claude-3-5-sonnet-20241022")

    # ------------------------------------------------------------------
    # Voice / Avatar APIs
    # ------------------------------------------------------------------
    deepgram_api_key: str = Field(..., description="Deepgram Nova-3 STT")
    elevenlabs_api_key: str = Field(..., description="ElevenLabs Multilingual v2 TTS")
    did_api_key: str = Field(..., description="D-ID Agents API for avatar lip-sync")

    # ------------------------------------------------------------------
    # Vector DB
    # ------------------------------------------------------------------
    pinecone_api_key: str = Field(..., description="Pinecone serverless")
    pinecone_environment: str = Field(default="us-east-1-aws")
    pinecone_index_name: str = Field(default="proxim-medical-kb")

    # ------------------------------------------------------------------
    # Adaption Adaptive Data
    # ------------------------------------------------------------------
    adaption_api_key: str = Field(..., description="Adaption API key from adaptionlabs.ai")
    adaption_base_url: str = Field(default="https://api.adaptionlabs.ai/v1")
    adaption_glossary_id: str = Field(
        default="pharma_terms_india_v1",
        description="Adaption glossary ID for pharma terminology (Indian markets)",
    )
    adaption_webhook_secret: str = Field(
        default="",
        description="HMAC secret for validating Adaption webhook payloads",
    )

    # ------------------------------------------------------------------
    # HuggingFace
    # ------------------------------------------------------------------
    hf_token: str = Field(..., description="HuggingFace write token")
    hf_dataset_repo: str = Field(default="proxim-ai/pharma-roleplay-multilingual")

    # ------------------------------------------------------------------
    # Kaggle
    # ------------------------------------------------------------------
    kaggle_username: str = Field(..., description="Kaggle username")
    kaggle_key: str = Field(..., description="Kaggle API key")
    kaggle_dataset_slug: str = Field(default="pharma-roleplay-multilingual")

    # ------------------------------------------------------------------
    # Infrastructure
    # ------------------------------------------------------------------
    database_url: str = Field(
        ...,
        description="PostgreSQL connection URL. e.g. postgresql+asyncpg://user:pass@host/db",
    )
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL",
    )
    kafka_bootstrap_servers: str = Field(
        default="localhost:9092",
        description="Kafka bootstrap servers (comma-separated)",
    )
    s3_bucket: str = Field(
        default="proxim-sessions",
        description="S3/R2 bucket for audio recordings and session exports",
    )
    s3_endpoint_url: str | None = Field(
        default=None,
        description="Custom S3 endpoint URL (for Cloudflare R2 or MinIO)",
    )
    aws_access_key_id: str = Field(default="")
    aws_secret_access_key: str = Field(default="")

    # ------------------------------------------------------------------
    # Application
    # ------------------------------------------------------------------
    environment: str = Field(default="development")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")
    secret_key: str = Field(..., description="Application secret key for JWT signing")
    cors_origins: list[str] = Field(default=["http://localhost:3000"])
    webhook_base_url: str = Field(
        default="http://localhost:8000",
        description=(
            "Base URL for webhook callbacks from Adaption. "
            "In production, use the public HTTPS URL."
        ),
    )

    # ------------------------------------------------------------------
    # Dataset pipeline
    # ------------------------------------------------------------------
    dataset_export_dir: str = Field(
        default="./exports",
        description="Local directory for Adaption export artifacts",
    )
    dataset_version: str = Field(default="1.0.0")
    adaption_target_languages: list[str] = Field(
        default=[
            "hi", "hi-en", "ta", "te", "bn", "mr", "kn", "gu", "ml",
        ],
        description="Indian languages for Adaption Expand (beyond English source)",
    )

    # ------------------------------------------------------------------
    # Compliance
    # ------------------------------------------------------------------
    compliance_rules_path: str = Field(
        default="proxim/data/compliance_rules/rules.yaml",
        description="Path to compliance rule definitions YAML",
    )
    compliance_ml_model_path: str = Field(
        default="proxim/models/compliance_classifier_v1",
        description="Path to fine-tuned DistilBERT compliance classifier",
    )
    compliance_ml_threshold: float = Field(
        default=0.85,
        description="Confidence threshold for ML compliance classifier to flag",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
