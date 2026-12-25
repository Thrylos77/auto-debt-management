"""Tests for optional, environment-driven database selection."""

import os

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from config.settings.base import BASE_DIR, _build_database_config


def test_sqlite_is_the_zero_configuration_fallback():
    database = _build_database_config({})

    assert database["ENGINE"] == "django.db.backends.sqlite3"
    assert database["NAME"] == BASE_DIR / "db.sqlite3"
    assert database["CONN_MAX_AGE"] == 0


def test_sqlite_accepts_an_explicit_database_path():
    database = _build_database_config(
        {"DB_ENGINE": "sqlite", "DB_NAME": "./local.sqlite3"}
    )

    assert database["ENGINE"] == "django.db.backends.sqlite3"
    assert database["NAME"] == "./local.sqlite3"


@pytest.mark.parametrize(
    ("configured_engine", "expected_engine"),
    [
        ("postgres", "django.db.backends.postgresql"),
        ("postgresql", "django.db.backends.postgresql"),
        ("mysql", "django.db.backends.mysql"),
        ("oracle", "django.db.backends.oracle"),
        ("mssql", "mssql"),  # Third-party backend identifier; driver is external.
    ],
)
def test_server_backend_is_selected_only_when_explicit(
    configured_engine, expected_engine
):
    database = _build_database_config(
        {"DB_ENGINE": configured_engine, "DB_NAME": "tls_cca"}
    )

    assert database["ENGINE"] == expected_engine
    assert database["NAME"] == "tls_cca"


def test_non_sqlite_backend_requires_database_name():
    with pytest.raises(ImproperlyConfigured, match="DB_NAME is required"):
        _build_database_config({"DB_ENGINE": "postgresql"})


def test_database_name_without_engine_is_rejected_instead_of_guessing():
    with pytest.raises(ImproperlyConfigured, match="Set DB_ENGINE explicitly"):
        _build_database_config({"DB_NAME": "tls_cca"})


def test_database_connection_age_must_be_non_negative_integer():
    with pytest.raises(ImproperlyConfigured, match="DB_CONN_MAX_AGE"):
        _build_database_config({"DB_CONN_MAX_AGE": "invalid"})

    with pytest.raises(ImproperlyConfigured, match="DB_CONN_MAX_AGE"):
        _build_database_config({"DB_CONN_MAX_AGE": "-1"})


def test_test_settings_preserve_the_selected_database_backend():
    """The test profile must honor DB_ENGINE, with SQLite only as fallback."""
    expected = _build_database_config(os.environ)

    assert settings.DATABASES["default"]["ENGINE"] == expected["ENGINE"]
    # Django replaces DATABASES['default']['NAME'] with an isolated test DB
    # name (for example, test_tls_cca_dev). DB_NAME retains the configured name.
    assert settings.DB_NAME == expected["NAME"]
