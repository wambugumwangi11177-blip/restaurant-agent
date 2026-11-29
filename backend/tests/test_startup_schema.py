"""Production boots from Alembic — not create_all before migrations."""
from __future__ import annotations

import pytest

import database


def test_create_all_disabled_on_postgres_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/aviary")
    monkeypatch.delenv("DB_SCHEMA_CREATE_ALL", raising=False)
    assert database.schema_uses_create_all() is False
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        database.init_db()


def test_create_all_allowed_on_sqlite(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./local.db")
    assert database.schema_uses_create_all() is True


def test_dockerfile_runs_alembic_before_gunicorn():
    text = open(database.__file__.replace("database.py", "Dockerfile")).read()
    assert "alembic upgrade head" in text
    assert "init_db()" not in text.split("alembic upgrade head")[0]