"""Shared database fixtures.

Safety rules, in this order:
1. TEST_DATABASE_URL unset  -> database tests are SKIPPED with a clear message.
2. Database name not ending with "_test" -> HARD ERROR, nothing runs.
3. Every database test starts from empty expenses (TRUNCATE ... RESTART IDENTITY).
"""
import os
from urllib.parse import urlparse

import pytest
from sqlalchemy import func, select, text


@pytest.fixture(scope="session")
def test_db_url():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set, so database tests are skipped.")
    name = urlparse(url).path.lstrip("/")
    if not name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run database tests: database {name!r} does not end with '_test'. "
            "Point TEST_DATABASE_URL at expenses_test so the dev database is never touched."
        )
    return url


@pytest.fixture(scope="session")
def session_factory(test_db_url):
    from expense_categorizer.db.session import make_session_factory

    return make_session_factory(test_db_url)


@pytest.fixture(scope="session")
def _migrated(session_factory):
    from expense_categorizer.db.models import CategoryRow

    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(CategoryRow))
    if count != 9:
        pytest.fail(
            "expenses_test is not migrated (expected 9 categories). Run alembic upgrade head "
            "with DATABASE_URL pointing at expenses_test first."
        )


@pytest.fixture
def db_session(session_factory, _migrated):
    """A clean database for every test: expenses emptied, ids restarted."""
    with session_factory.begin() as session:
        session.execute(text("TRUNCATE expenses RESTART IDENTITY"))
    with session_factory() as session:
        yield session
