"""Application settings. Every value can be overridden with an environment variable.

Design rule (12-factor): no secrets or environment-specific values in code.
The defaults are chosen so the app runs with zero configuration (no LLM, no DB server).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "FinMatch"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    DATA_DIR: Path = ROOT_DIR / "data"
    # SQLite file for sessions / events. On Render free tier the disk is ephemeral (demo-grade).
    DB_PATH: Path = ROOT_DIR / "runtime" / "finmatch.db"

    # ---- LLM (all optional: the platform is fully functional with LLM_PROVIDER=none) ----
    # none | ollama | openai | anthropic
    LLM_PROVIDER: str = "none"
    LLM_MODEL: str = ""
    LLM_TIMEOUT_S: float = 20.0
    LLM_MAX_TOKENS: int = 300
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    # OpenAI-compatible endpoint: works for OpenAI, Groq, DeepSeek, xAI Grok, Together, etc.
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # ---- Retrieval ----
    # tfidf (default, zero-dependency) | ollama (dense nomic-embed-text, cached on disk)
    EMBEDDINGS: str = "tfidf"
    EMBED_MODEL: str = "nomic-embed-text"
    RAG_TOP_K: int = 4
    RAG_MIN_SCORE: float = 0.12  # min normalised hybrid score to count as relevant

    # ---- Recommendation ----
    # Points (0-100 scale) that the collaborative "people like you" signal may add. 0 disables.
    COLLAB_WEIGHT: float = 5.0
    TOP_N: int = 3

    # ---- Security / web ----
    ADMIN_TOKEN: str = ""  # when set, /api/admin/* requires header X-Admin-Token
    CORS_ORIGINS: str = "*"
    REDIRECT_ALLOWED_HOSTS: str = "example.com"


@lru_cache
def get_settings() -> Settings:
    return Settings()
