import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent


def _default_db() -> str:
    # Vercel's filesystem is read-only except /tmp.
    return "/tmp/agent.db" if os.getenv("VERCEL") else str(BASE_DIR / "data" / "agent.db")


def _origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,https://agentic-ai-prototype.vercel.app")
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


@dataclass
class Settings:
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip(), repr=False)
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b")
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip(), repr=False)
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL") or "gpt-5.6-terra")
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL") or "text-embedding-3-small")
    # A Postgres address. Without one, sessions are kept in a SQLite file.
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip(), repr=False)
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH") or _default_db())
    allowed_origins: list[str] = field(default_factory=_origins)
    # Only enable behind a proxy that overwrites X-Real-IP (Vercel does).
    # Otherwise callers could forge the header and dodge the per-IP limit.
    trust_proxy: bool = field(
        default_factory=lambda: os.getenv("TRUST_PROXY", "1" if os.getenv("VERCEL") else "0") == "1"
    )
    session_ttl_seconds: int = field(default_factory=lambda: int(os.getenv("SESSION_TTL_SECONDS", "7200")))
    chats_per_minute: int = field(default_factory=lambda: int(os.getenv("CHATS_PER_MINUTE", "10")))
    sessions_per_hour: int = field(default_factory=lambda: int(os.getenv("SESSIONS_PER_HOUR", "20")))
    model_calls_per_day: int = field(default_factory=lambda: int(os.getenv("MODEL_CALLS_PER_DAY", "500")))


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    return Settings()
