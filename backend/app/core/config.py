from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_db_url(url: str) -> tuple[str, bool]:
    """Convert postgres:// or postgresql:// to asyncpg format and extract SSL flag."""
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    query_params = dict(parse_qsl(parsed.query))
    ssl_mode = query_params.pop("sslmode", None)
    query_params.pop("channel_binding", None)
    requires_ssl = ssl_mode in ("require", "verify-ca", "verify-full") or query_params.get("ssl") == "require"
    query_params.pop("ssl", None)

    cleaned = urlunparse(parsed._replace(query=urlencode(query_params)))
    return cleaned, requires_ssl


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = ""
    jwt_secret: str = "dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7

    google_api_key: str = ""
    google_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    data_dir: Path = Path(__file__).resolve().parents[3] / "data" / "twiggy_genie_v1"

    @property
    def async_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError(
                "DATABASE_URL is not set. Add your Neon PostgreSQL URL to backend/.env"
            )
        url, _ = _normalize_db_url(self.database_url)
        return url

    @property
    def db_requires_ssl(self) -> bool:
        if not self.database_url:
            return False
        _, requires_ssl = _normalize_db_url(self.database_url)
        return requires_ssl


settings = Settings()
