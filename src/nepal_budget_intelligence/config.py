from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_path: Path = Path("data/nepal_budget.db")
    raw_dir: Path = Path("data/raw")
    user_agent: str = "NepalBudgetIntelligence/0.1 (+public-interest research)"
    request_timeout: float = 45
    max_download_mb: int = 100
    max_pdf_pages: int = 25
    ca_bundle: Path | None = None
    verify_ssl: bool = True

    model_config = SettingsConfigDict(env_file=".env", env_prefix="NBI_")


@lru_cache
def get_settings() -> Settings:
    return Settings()
