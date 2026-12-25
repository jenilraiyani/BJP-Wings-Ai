from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_prefix="QUERYCRAFT_", extra="ignore"
    )

    encryption_key: str = ""
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_hosts: str = "localhost,127.0.0.1"

    query_timeout_seconds: int = 30
    query_max_rows: int = 500
    connect_timeout_seconds: int = 8
    model_timeout_seconds: int = 180
    max_upload_mb: int = 20
    min_training_examples: int = 20

    @property
    def resolved_data_dir(self) -> Path:
        path = self.data_dir if self.data_dir.is_absolute() else BACKEND_DIR / self.data_dir
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_database_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.resolved_data_dir / 'querycraft.db').as_posix()}"

    @property
    def checkpoints_dir(self) -> Path:
        path = self.resolved_data_dir / "checkpoints"
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
