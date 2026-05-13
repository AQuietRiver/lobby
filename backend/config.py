from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://user:password@localhost:5432/lobbytrace"
    congress_api_key: str = ""
    fec_api_key: str = ""
    lda_api_key: str = ""
    lda_base_url: str = "https://lda.senate.gov/api/v1"
    govinfo_api_key: str = ""
    # SEC EDGAR — no key required but a valid User-Agent is mandatory per SEC policy.
    # Format: "AppName/Version (contact@email.com)"
    sec_user_agent: str = "LobbyTrace/1.0 (admin@example.com)"
    # Optional: OpenSecrets live API key (currently only local-export mode is used)
    opensecrets_api_key: str = ""
    lobbytrace_snapshot_url: str = ""
    lobbytrace_enable_local_ingestion: bool = False
    lobbytrace_auto_refresh_snapshot: bool = True
    debug: bool = True
    cors_origins: str = "http://localhost:5173"

    @field_validator("debug", mode="before")
    @classmethod
    def coerce_debug(cls, value):
        if isinstance(value, bool):
            return value
        if value is None:
            return True

        normalized = str(value).strip().lower()
        if normalized in {"1", "true", "yes", "on", "debug", "development", "dev"}:
            return True
        if normalized in {"0", "false", "no", "off", "release", "production", "prod"}:
            return False
        return True

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
