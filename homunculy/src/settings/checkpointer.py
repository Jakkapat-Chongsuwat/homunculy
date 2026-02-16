"""Checkpointer configuration settings."""

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

CheckpointerType = Literal["sqlite", "postgres", "memory"]


class CheckpointerSettings(BaseSettings):
    """Checkpointer configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="CHECKPOINTER_",
        case_sensitive=False,
        extra="ignore",
    )

    type: CheckpointerType = Field(
        default="sqlite",
        description="Checkpointer type: sqlite, postgres, or memory",
    )

    sqlite_path: str = Field(
        default="data/checkpoints.db",
        description="SQLite database path for checkpoints",
    )


checkpointer_settings = CheckpointerSettings()
