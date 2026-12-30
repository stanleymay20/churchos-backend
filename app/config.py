"""Environment-based settings. Optional services stay optional so the API can
start without them and report what is missing instead of crashing on import."""
import os
from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "staging", "production"] = "production"
    database_url: str = "sqlite:///./churchos.db"
    cors_origins: str = ""

    firebase_project_id: str = ""
    firebase_service_account_path: str = ""
    firebase_service_account_json: str = ""
    bootstrap_admin_uids: str = ""
    # Google's own library reads this variable and then accepts UNSIGNED tokens. Local tests only.
    firebase_auth_emulator_host: str = ""

    enable_ai_characters: bool = False
    openai_api_key: str = ""
    openai_model: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return _split(self.cors_origins)

    @property
    def bootstrap_admin_uid_set(self) -> set[str]:
        return set(_split(self.bootstrap_admin_uids))

    @property
    def firebase_configured(self) -> bool:
        return bool(
            self.firebase_service_account_path or self.firebase_service_account_json
            or (self.firebase_auth_emulator_host and self.firebase_project_id)
        )

    @property
    def sqlalchemy_url(self) -> str:
        # Hosts hand out postgres:// or postgresql:// URLs. Name the driver explicitly,
        # because SQLAlchemy's default PostgreSQL driver changed in 2.1.
        for prefix in ("postgres://", "postgresql://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg2://" + self.database_url[len(prefix):]
        return self.database_url

    @model_validator(mode="after")
    def _deployed_environments_are_strict(self) -> "Settings":
        if self.environment in {"staging", "production"}:
            if self.firebase_auth_emulator_host or os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
                raise ValueError("FIREBASE_AUTH_EMULATOR_HOST turns off token checks and is refused here")
            if self.sqlalchemy_url.startswith("sqlite"):
                raise ValueError("DATABASE_URL must be PostgreSQL in staging and production")
            if "*" in self.cors_origin_list:
                raise ValueError("CORS_ORIGINS must list exact origins, not *")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
