"""
Application settings loaded from environment variables.
"""

from functools import lru_cache
from typing import Literal

from pydantic import ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration."""

    model_config = ConfigDict(env_file="env/dev.env", case_sensitive=False)

    # BACnet
    bacnet_ip: str
    bacnet_device_id: int
    bacnet_bbmd_address: str | None = None
    bacnet_mock: bool = False

    # SAML
    saml_idp_metadata_url: str
    saml_sp_entity_id: str
    saml_sp_base_url: str

    # Session
    session_secret: str

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/dart-bms.db"
    history_retention_days: int = 90

    # App
    environment: Literal["dev", "preprod", "prod"] = "dev"
    log_level: str = "INFO"
    app_port: int = 8000


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Get cached settings singleton."""
    return Settings()
