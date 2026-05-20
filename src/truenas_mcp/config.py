from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRUENAS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    url: str
    api_key: SecretStr
    username: str = "root"
    allow_write: bool = False
    verify_tls: bool = True

    mcp_transport: Literal["streamable-http", "sse"] = "streamable-http"
    mcp_host: str = "0.0.0.0"  # noqa: S104
    mcp_port: int = Field(default=8000, ge=1, le=65535)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
