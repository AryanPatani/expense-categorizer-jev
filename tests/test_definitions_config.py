"""Unit tests for definition versions and settings validation.

The from_env tests run in an empty folder with a scrubbed environment, so they
never read your real .env and never see your terminal's real DATABASE_URL.
"""
import pytest

from expense_categorizer.config import Settings
from expense_categorizer.definitions import CATEGORY_NAMES, DEFINITIONS, get_definitions

EXPECTED_CATEGORIES = {
    "food", "groceries", "transport", "bills", "shopping",
    "entertainment", "health", "travel", "other",
}

ENV_VARS = [
    "CATEGORIZER_MODE", "JEV_MODEL", "DEFINITIONS_VERSION",
    "CONFIDENCE_THRESHOLD", "MAX_NOTE_LENGTH", "MAX_BATCH_ROWS",
    "MAX_UPLOAD_BYTES", "DATABASE_URL",
]


def _clean_env(monkeypatch, tmp_path):
    """Point pytest at an empty folder so no real .env is ever read."""
    monkeypatch.chdir(tmp_path)
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)


@pytest.mark.parametrize("version", ["v0", "v1", "v2"])
def test_every_version_has_the_same_nine_names(version):
    assert set(DEFINITIONS[version]) == EXPECTED_CATEGORIES


def test_category_names_match_v2():
    assert set(CATEGORY_NAMES) == EXPECTED_CATEGORIES
    assert len(CATEGORY_NAMES) == 9


def test_get_definitions_returns_the_requested_version():
    assert get_definitions("v1") == DEFINITIONS["v1"]


def test_get_definitions_rejects_unknown_version():
    with pytest.raises(ValueError, match="v9"):
        get_definitions("v9")


def test_settings_rejects_invalid_mode():
    with pytest.raises(ValueError, match="CATEGORIZER_MODE"):
        Settings(categorizer_mode="gpt")


def test_settings_rejects_invalid_definitions_version():
    with pytest.raises(ValueError, match="DEFINITIONS_VERSION"):
        Settings(definitions_version="v9")


@pytest.mark.parametrize("threshold", [-0.1, 1.1, 2.0])
def test_settings_rejects_threshold_outside_zero_to_one(threshold):
    with pytest.raises(ValueError, match="CONFIDENCE_THRESHOLD"):
        Settings(confidence_threshold=threshold)


@pytest.mark.parametrize("field", ["max_note_length", "max_batch_rows", "max_upload_bytes"])
@pytest.mark.parametrize("bad", [0, -1])
def test_settings_rejects_non_positive_limits(field, bad):
    with pytest.raises(ValueError, match="size limits"):
        Settings(**{field: bad})


def test_from_env_defaults_with_empty_environment(monkeypatch, tmp_path):
    _clean_env(monkeypatch, tmp_path)
    assert Settings.from_env() == Settings()


def test_from_env_reads_each_variable(monkeypatch, tmp_path):
    _clean_env(monkeypatch, tmp_path)
    monkeypatch.setenv("CATEGORIZER_MODE", "jev")
    monkeypatch.setenv("JEV_MODEL", "jev-9.9.9")
    monkeypatch.setenv("DEFINITIONS_VERSION", "v1")
    monkeypatch.setenv("CONFIDENCE_THRESHOLD", "0.5")
    monkeypatch.setenv("MAX_NOTE_LENGTH", "50")
    monkeypatch.setenv("MAX_BATCH_ROWS", "10")
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "100")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/expenses_test")
    settings = Settings.from_env()
    assert settings.categorizer_mode == "jev"
    assert settings.jev_model == "jev-9.9.9"
    assert settings.definitions_version == "v1"
    assert settings.confidence_threshold == 0.5
    assert settings.max_note_length == 50
    assert settings.max_batch_rows == 10
    assert settings.max_upload_bytes == 100
    assert settings.database_url == "postgresql+psycopg://u:p@localhost:5432/expenses_test"


def test_from_env_normalizes_mode_and_blank_database_url(monkeypatch, tmp_path):
    _clean_env(monkeypatch, tmp_path)
    monkeypatch.setenv("CATEGORIZER_MODE", " JEV ")
    monkeypatch.setenv("DATABASE_URL", "   ")
    settings = Settings.from_env()
    assert settings.categorizer_mode == "jev"
    assert settings.database_url is None
