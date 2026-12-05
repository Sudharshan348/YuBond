from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="YUBI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    engine_version: str = "0.1.0"
    schema_version: str = "1"
    app_name: str = "YuBond"

    data_dir: Path = Path("data/runtime")
    snapshot_dir: Path = Path("data/runtime/snapshots")
    database_path: Path = Path("data/runtime/yubond.sqlite3")
    snapshot_max_age_seconds: int = Field(default=86_400, ge=0)
    future_timestamp_tolerance_seconds: int = Field(default=300, ge=0)
    max_batch_size: int = Field(default=10_000, ge=1)
    max_concurrent_pricing: int = Field(default=8, ge=1)
    pricing_queue_timeout_seconds: float = Field(default=2.0, gt=0)
    curve_cache_size: int = Field(default=128, ge=1)
    idempotency_key_max_length: int = Field(default=200, ge=1)
    api_key: str | None = None
    log_level: str = "INFO"

    def prepare_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

    def ensure_storage_writable(self) -> bool:
        probe = self.data_dir / ".write-probe"
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError:
            return False
        return True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
