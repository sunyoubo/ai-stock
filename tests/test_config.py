import pytest
from pydantic import ValidationError

from app.config import Settings


def test_database_url_is_read_from_environment(monkeypatch):
    database_url = "sqlite:///./config-test.db"
    monkeypatch.setenv("DATABASE_URL", database_url)

    settings = Settings(_env_file=None)

    assert settings.DATABASE_URL == database_url


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None)
