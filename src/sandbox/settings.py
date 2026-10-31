"""The one settings object. Read by the runner and the API, never by domain or core.

`.env` is found at the repository root, not in the working directory, so the API, the CLI
and the scripts read the same file wherever they are started from. A process environment
variable of the same name overrides it; an empty value counts as not set.

The live-client settings (concurrency, timeouts, spend cap, call log directory) are
operational: they never enter a run's config hash (Stage 3 plan section 3, "Config").
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_ignore_empty=True, extra="ignore")

    openrouter_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    sim_model: str | None = None
    judge_model: str = "google/gemini-3.1-flash-lite"
    database_path: Path = Path("data/sandbox.db")
    # Which table API runs copy residents from. "real" needs survey/respondents.csv (U3).
    respondents: Literal["synthetic", "real"] = "synthetic"
    # Seconds between ticks of a run without a live model started from the API, so a person
    # can watch and stop it. Operational: a no-AI run otherwise ends in about a second.
    tick_pause_s: float = 0.0

    # Live client (Stage 3 plan section 4 "Client"; U4: a $2 spend cap per run).
    openrouter_concurrency: int = 8
    spend_cap_usd: float = 2.0
    connect_timeout_s: float = 10.0
    read_timeout_s: float = 30.0
    call_log_dir: Path = Path("data/calls")


@lru_cache
def get_settings() -> Settings:
    return Settings()
