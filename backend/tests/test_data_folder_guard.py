"""The test suite never reads or writes the user's own data folder by accident (see tests/conftest.py)."""
from __future__ import annotations

import os
from pathlib import Path

from tests.conftest import REAL_DATA_DIR


def test_the_default_data_folder_of_a_test_is_a_throw_away_one():
    from strata import config
    env = Path(os.environ["STRATA_DATA_DIR"]).resolve()
    assert env != REAL_DATA_DIR.resolve() and REAL_DATA_DIR.resolve() not in env.parents
    assert config._data_dir() == env  # what the application falls back on when a test sets nothing
    assert config.Settings().db_path.parent == env


def test_recording_a_model_call_does_not_reach_the_real_database(tmp_path):
    """The mocked provider calls of the older tests write usage rows wherever the application database is: that must be the
    test's folder (or the throw-away default), never the repository's data/app.db."""
    from strata import config
    from strata.api import db
    real_db = REAL_DATA_DIR / "app.db"
    before = (real_db.stat().st_mtime_ns, real_db.stat().st_size) if real_db.exists() else None
    old = config.get_settings()
    try:
        config._settings = None  # as in a test that never pointed the application anywhere
        assert config.get_settings().db_path != real_db
        db.init_db()
        assert config.get_settings().db_path.exists()
    finally:
        config._settings = old
    assert before == ((real_db.stat().st_mtime_ns, real_db.stat().st_size) if real_db.exists() else None)


def test_a_test_that_damages_the_environment_does_not_send_the_next_one_to_the_keychain_1():
    os.environ.pop("STRATA_SECRET_STORE", None)  # what an in-process environment scrub did


def test_a_test_that_damages_the_environment_does_not_send_the_next_one_to_the_keychain_2(tmp_path):
    from strata import config
    from strata.api import settings
    assert os.environ["STRATA_SECRET_STORE"] == "file" and settings.secret_backend() == "file"
    old = config.get_settings()
    try:
        config.override_settings(data_dir=tmp_path)
        from strata.api import db
        db.init_db()
        settings.set_secret("OPENAI_API_KEY", "sk-test-not-a-key")
        assert settings.secret_source("OPENAI_API_KEY") == settings.STORE_LABEL["file"] and (tmp_path / "secrets.json").exists()
        settings.set_secret("OPENAI_API_KEY", None)
    finally:
        config._settings = old
        settings._cache.clear()


def test_the_operating_systems_credential_store_cannot_be_reached_from_a_test(monkeypatch):
    import pytest

    from strata.api import settings
    for cmd in (["security", "find-generic-password", "-s", "strata-research", "-a", "X"], ["/usr/bin/security", "-i"], ["secret-tool", "lookup", "service", "x"]):
        with pytest.raises(AssertionError, match="credential store"):
            settings._run(cmd)
    monkeypatch.setenv("STRATA_SECRET_STORE", "keychain")  # even a test that switches the backend on without stubbing the command
    with pytest.raises(AssertionError, match="credential store"):
        settings._store_set("OPENAI_API_KEY", "sk-test-not-a-key")
    with pytest.raises(AssertionError, match="credential store"):
        settings._store_find("OPENAI_API_KEY")
    settings._cache.clear()
