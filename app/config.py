from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str
    # SQL statement logging (echo). Off by default: it generates ~1GB of logs per day.
    SQL_ECHO: bool = False

    # JWT
    JWT_SECRET_KEY: str = "dev-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24
    APP_ENCRYPTION_KEY: str = ""

    # Feishu OAuth
    FEISHU_APP_ID: str = ""
    FEISHU_APP_SECRET: str = ""
    FEISHU_REDIRECT_URI: str = ""

    # App
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000

    # Optional read-only MCP server (separate process, no scheduler).
    MCP_API_KEY: str = ""
    MCP_HOST: str = "127.0.0.1"
    MCP_PORT: int = 8001
    MCP_ALLOWED_HOSTS: str = "localhost,127.0.0.1,[::1]"
    MCP_ALLOWED_ORIGINS: str = ""
    MCP_NEWS_ENABLED: bool = True
    MCP_TRUSTED_PROXIES: str = "127.0.0.1/32,::1/128"

    # Logging
    LOG_DIR: str = "logs"
    LOG_MAX_BYTES: int = 100 * 1024 * 1024
    LOG_RETENTION_DAYS: int = 3

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
