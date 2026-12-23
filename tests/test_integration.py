"""Optional LIVE test: exactly one real model call.

Skipped unless RUN_LIVE_TESTS=1 and TYPESAFE_API_KEY are both set. CI runs
`pytest -m "not integration"`, so this never runs there and never spends credits.
"""
import os

import pytest

from expense_categorizer.definitions import CATEGORY_NAMES

pytestmark = pytest.mark.integration

RUN_LIVE = os.environ.get("RUN_LIVE_TESTS") == "1" and bool(os.environ.get("TYPESAFE_API_KEY"))


@pytest.mark.skipif(not RUN_LIVE, reason="Live test: needs RUN_LIVE_TESTS=1 and TYPESAFE_API_KEY.")
def test_live_single_call_smoke():
    from expense_categorizer.categorizer.jev import JevCategorizer
    from expense_categorizer.config import Settings
    from expense_categorizer.definitions import get_definitions

    settings = Settings.from_env()
    categorizer = JevCategorizer(
        model=settings.jev_model,
        definitions=get_definitions(settings.definitions_version),
        definitions_version=settings.definitions_version,
    )
    out = categorizer.categorize("uber trip", 320)
    assert out.category in CATEGORY_NAMES
    assert 0.0 <= out.confidence <= 1.0
