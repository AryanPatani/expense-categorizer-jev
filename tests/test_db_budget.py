"""Budget guard tests. The database ones need expenses_test migrated to 0002.
The last two run fully offline: no database, no network, no key."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from expense_categorizer.budget import reserve

UTC = timezone.utc


def _reset(session_factory, total_used=0, day=None, day_used=0):
    with session_factory.begin() as session:
        session.execute(
            text("UPDATE live_budget SET total_used = :t, day = :d, day_used = :u WHERE id = 1"),
            {"t": total_used, "d": day, "u": day_used},
        )


def _read(session_factory):
    with session_factory() as session:
        return session.execute(text("SELECT total_used, day, day_used FROM live_budget WHERE id = 1")).one()


def test_reserve_under_limit(session_factory, db_session):
    _reset(session_factory)
    assert reserve(session_factory, 24000, 2400) is True
    assert reserve(session_factory, 24000, 2400) is True
    assert _read(session_factory) == (2, datetime.now(UTC).date(), 2)


def test_reserve_daily_limit(session_factory, db_session):
    today = datetime.now(UTC).date()
    _reset(session_factory, total_used=0, day=today, day_used=2399)
    assert reserve(session_factory, 24000, 2400) is True
    assert reserve(session_factory, 24000, 2400) is False


def test_reserve_total_limit(session_factory, db_session):
    _reset(session_factory, total_used=23999, day=datetime.now(UTC).date(), day_used=0)
    assert reserve(session_factory, 24000, 2400) is True
    assert reserve(session_factory, 24000, 2400) is False


def test_reserve_new_day(session_factory, db_session):
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    _reset(session_factory, total_used=100, day=yesterday, day_used=2400)
    assert reserve(session_factory, 24000, 2400) is True
    assert _read(session_factory) == (101, datetime.now(UTC).date(), 1)


def test_stale_date_cannot_reset_a_full_day(session_factory, db_session):
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)
    _reset(session_factory, total_used=0, day=today, day_used=2400)
    assert reserve(session_factory, 24000, 2400, today=yesterday) is False
    assert _read(session_factory) == (0, today, 2400)


def test_concurrent_last_slot(session_factory, db_session):
    import threading

    _reset(session_factory, total_used=4, day=datetime.now(UTC).date(), day_used=4)
    results = []

    def worker():
        results.append(reserve(session_factory, 5, 5))

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(results) == 1  # exactly one winner for the last slot


def test_fail_closed_without_database():
    # An empty SQLite database has no live_budget table, so the reservation
    # raises a genuine database error. No network involved, instant result.
    from expense_categorizer.db.session import make_session_factory

    dead = make_session_factory("sqlite://")
    assert reserve(dead, 24000, 2400) is False


def test_retries_disabled(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def system_one(self, **kwargs):
            from types import SimpleNamespace

            return SimpleNamespace(
                answers={
                    "category": SimpleNamespace(choice="food", confidence=0.9, probabilities={"food": 0.9}),
                    "recurring": SimpleNamespace(noul=0.0),
                }
            )

    monkeypatch.setattr("typesafe_sdk.TypeSafeClient", FakeClient)
    monkeypatch.setenv("TYPESAFE_API_KEY", "dummy")

    from expense_categorizer.categorizer.jev import JevCategorizer
    from expense_categorizer.definitions import get_definitions

    JevCategorizer(model="jev-test", definitions=get_definitions("v2")).categorize("note")
    assert captured["retry"].max_retries == 0
