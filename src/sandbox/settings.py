"""The one settings object. Read by the runner and the API, never by domain or core."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    openrouter_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    sim_model: str | None = None
    judge_model: str = "google/gemini-3.1-flash-lite"
    database_path: Path = Path("data/sandbox.db")


@lru_cache
def get_settings() -> Settings:
    return Settings()
