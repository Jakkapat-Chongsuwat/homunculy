"""Gateway settings."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    """Gateway configuration settings."""

    model_config = SettingsConfigDict(
        env_prefix="GATEWAY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    use_sqlite: bool = Field(default=True)
    sqlite_file: str = Field(default="data/sessions.db", description="SQLite session file")
    redis_embedded: bool = Field(default=False, description="Use embedded Redis (redislite)")
    redis_file: str = Field(default=".homunculy-redis.db", description="Embedded Redis data file")
    use_dual_system: bool = Field(
        default=True,
        description="Enable dual-system router (reflex + cognition).",
    )
    enable_reflex: bool = Field(
        default=True,
        description="Enable reflex short-circuit responses when dual-system is enabled.",
    )
    channels_config_file: str = Field(
        default="config/channels.json", description="Channel routing config file"
    )


gateway_settings = GatewaySettings()
