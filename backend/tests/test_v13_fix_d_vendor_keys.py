"""V13 fix (api-db-security-12): a provider key saved under Settings is the key the older providers use.

Polygon, Databento and ORATS read their key from the environment at import only, while Settings stores what the user enters in
the credential store and then reports it as set: the provider still said "not configured". The values here are synthetic
placeholders in the test's file credential store.
"""
from __future__ import annotations

import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


@pytest.mark.parametrize("cls,name", [("Polygon", "POLYGON_API_KEY"), ("Databento", "DATABENTO_API_KEY"), ("Orats", "ORATS_API_KEY")])
def test_a_key_saved_under_settings_configures_the_provider(tmp_settings, monkeypatch, cls, name):
    from strata.api import settings
    from strata.data.providers import vendors
    for env in (name, "MASSIVE_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    from strata.config import override_settings
    override_settings(polygon_api_key="", databento_api_key="", orats_api_key="")  # nothing in the environment-read fields
    assert getattr(vendors, cls)().configured() is False
    settings.set_secret(name, "synthetic-placeholder-not-a-key")
    settings._cache.clear()
    p = getattr(vendors, cls)()
    assert p.key == "synthetic-placeholder-not-a-key"
    if cls != "Databento":  # Databento is also "not configured" while its Python package is not installed
        assert p.configured() is True
    settings.set_secret(name, None)
