"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Dataset-verified bounds (docs/DATA_NOTES.md)
SPICE_LEVEL_MIN = 0
SPICE_LEVEL_MAX = 5
PRICE_BAND_MIN = 1
PRICE_BAND_MAX = 3

VALID_DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
VALID_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Chennai",
    "Delhi",
    "Hyderabad",
    "Mumbai",
    "Pune",
)
TRACKED_ALLERGENS: tuple[str, ...] = (
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut",
)


def normalize_database_url(url: str) -> str:
    """Normalize Postgres/SQLite URLs to async SQLAlchemy driver schemes."""
    raw = url.strip()
    if raw.startswith("postgres://"):
        return "postgresql+psycopg://" + raw[len("postgres://") :]
    if raw.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw[len("postgresql://") :]
    if raw.startswith("sqlite:///") and not raw.startswith("sqlite+aiosqlite:///"):
        return "sqlite+aiosqlite:///" + raw[len("sqlite:///") :]
    if raw == "sqlite://":
        return "sqlite+aiosqlite://"
    return raw


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core runtime
    app_env: str = "development"
    public_url: str = "http://127.0.0.1:8000"
    allowed_hosts: str = "127.0.0.1:*,localhost:*"
    allowed_origins: str = "http://127.0.0.1:*,http://localhost:*"
    session_secret: str = "dev-insecure-change-me"
    cookie_secure: bool = False

    # Database
    database_url: str = "sqlite+aiosqlite:///./twiggy.db"

    # Dataset
    data_dir: Path = Path("data/twiggy_genie_v1")
    dataset_url: str = (
        "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
    )

    # Commerce & safety defaults
    delivery_fee: int = 0
    avg_speed_kmh: float = 20.0
    sim_speed: float = 1.0
    twiggy_now: str | None = None
    high_value_threshold: int = 2000
    confirmation_ttl_seconds: int = 300
    api_token_ttl_days: int = 30
    session_token_ttl_hours: int = 12
    eval_rate_limit_per_min: int = 120

    # LLM providers (optional; default FakeLLM keeps tests offline)
    llm_provider: str = "fake"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    gemini_tts_voice: str = "Kore"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    genie_max_tool_calls: int = 8

    @field_validator(
        "app_env",
        "public_url",
        "session_secret",
        "llm_provider",
        "llm_model",
        "llm_api_key",
        "llm_base_url",
        "gemini_api_key",
        "gemini_model",
        "gemini_tts_model",
        "gemini_tts_voice",
        "groq_api_key",
        "groq_model",
        "openrouter_api_key",
        "openrouter_model",
        mode="before",
    )
    @classmethod
    def _strip_whitespace(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @property
    def async_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]

    @property
    def allowed_origins_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
