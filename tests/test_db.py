"""Database tests. They run only against a *_test database (see conftest.py)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from expense_categorizer.api.main import create_app
from expense_categorizer.categorizer.fake import FakeCategorizer
from expense_categorizer.config import Settings
from expense_categorizer.db.models import ExpenseRow
from expense_categorizer.reports import monthly_totals, review_share, top_categories
from expense_categorizer.repository_sql import SqlExpenseRepository

UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))  # no extra packages needed for a fixed offset


def _row(label="x", predicted="food", confidence=0.9, status="auto", corrected=None,
         amount=None, created_at=None, source="test"):
    return ExpenseRow(
        label=label, predicted_category=predicted, confidence=confidence, status=status,
        corrected_category=corrected, amount=amount, created_at=created_at, source=source,
    )


def test_data_survives_new_app_instance(test_db_url, db_session):
    settings = Settings(database_url=test_db_url)
    app1 = create_app(settings=settings, categorizer=FakeCategorizer())
    created = app1.state.repo.add(
        label="uber trip", amount=320, predicted_category="transport",
        confidence=0.92, status="auto", source="fake",
    )
    app2 = create_app(settings=settings, categorizer=FakeCategorizer())
    found = app2.state.repo.get(created.id)
    assert found is not None
    assert found.id == created.id
    assert found.label == "uber trip"
    assert found.amount == 320


def test_db_rejects_unknown_category(db_session):
    db_session.add(_row(predicted="nonsense", confidence=0.5))
    with pytest.raises(IntegrityError, match="expenses_predicted_category_fkey"):
        db_session.commit()


def test_db_rejects_confidence_over_one(db_session):
    db_session.add(_row(confidence=1.5))
    with pytest.raises(IntegrityError, match="ck_expenses_confidence_range"):
        db_session.commit()


def test_db_rejects_negative_amount(db_session):
    db_session.add(_row(amount=-5, confidence=0.5))
    with pytest.raises(IntegrityError, match="ck_expenses_amount_nonneg"):
        db_session.commit()


def test_db_rejects_bad_status(db_session):
    db_session.add(_row(confidence=0.5, status="corrected"))
    with pytest.raises(IntegrityError, match="ck_expenses_status"):
        db_session.commit()


def test_review_share_counts_routing_and_corrections(db_session):
    db_session.add(_row(label="a", predicted="food", status="auto"))
    db_session.add(_row(label="b", predicted="food", status="auto", corrected="groceries"))
    db_session.add(_row(label="c", predicted="other", confidence=0.4, status="needs_review"))
    db_session.commit()
    assert review_share(db_session) == {
        "total": 3, "auto": 2, "needs_review": 1,
        "review_share": pytest.approx(1 / 3),
        "corrected": 1, "auto_corrected": 1,
    }


def test_monthly_totals_group_by_utc_month(db_session):
    db_session.add(_row(label="nov food", predicted="food", amount=100,
                        created_at=datetime(2026, 11, 5, 10, 0, tzinfo=UTC)))
    db_session.add(_row(label="nov food 2", predicted="food", amount=50,
                        created_at=datetime(2026, 11, 6, 10, 0, tzinfo=UTC)))
    # 1 Nov 03:00 in India is 31 Oct 21:30 UTC, so this belongs to October.
    db_session.add(_row(label="boundary", predicted="groceries", amount=200,
                        created_at=datetime(2026, 11, 1, 3, 0, tzinfo=IST)))
    db_session.add(_row(label="oct review", predicted="other", confidence=0.4,
                        status="needs_review", amount=25,
                        created_at=datetime(2026, 10, 10, 12, 0, tzinfo=UTC)))
    # A month whose only row has no amount: total 0, but the row still counts.
    db_session.add(_row(label="no amount", predicted="bills", amount=None,
                        created_at=datetime(2026, 12, 2, 12, 0, tzinfo=UTC)))
    db_session.commit()
    rows = monthly_totals(db_session)
    assert [(r["month"].isoformat(), r["category"], r["total"], r["expenses"]) for r in rows] == [
        ("2026-10-01", "groceries", 200.0, 1),
        ("2026-10-01", "needs_review", 25.0, 1),
        ("2026-11-01", "food", 150.0, 2),
        ("2026-12-01", "bills", 0.0, 1),
    ]


def test_top_categories_rank_and_share(db_session):
    november = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
    october = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)
    db_session.add(_row(label="t1", predicted="travel", amount=1000, created_at=november))
    db_session.add(_row(label="f1", predicted="food", amount=100, created_at=november))
    db_session.add(_row(label="b1", predicted="bills", amount=50, created_at=november))
    db_session.add(_row(label="t2", predicted="travel", amount=500, created_at=october))
    db_session.add(_row(label="f2", predicted="food", amount=400, created_at=october))
    # Unreviewed spend must not move any rank or percentage.
    db_session.add(_row(label="big review", predicted="other", confidence=0.4,
                        status="needs_review", amount=9999, created_at=november))
    db_session.commit()
    rows = top_categories(db_session)
    assert [(r["month"].isoformat(), r["category"], r["total"], r["rank"], r["pct_of_month"])
            for r in rows] == [
        ("2026-11-01", "travel", 1000.0, 1, 87.0),
        ("2026-11-01", "food", 100.0, 2, 8.7),
        ("2026-11-01", "bills", 50.0, 3, 4.3),
        ("2026-10-01", "travel", 500.0, 1, 55.6),
        ("2026-10-01", "food", 400.0, 2, 44.4),
    ]


def test_monthly_totals_filters_by_year(db_session):
    db_session.add(_row(label="old", predicted="food", amount=100,
                        created_at=datetime(2025, 6, 10, 12, 0, tzinfo=UTC)))
    db_session.add(_row(label="new", predicted="food", amount=50,
                        created_at=datetime(2026, 6, 10, 12, 0, tzinfo=UTC)))
    db_session.commit()
    rows = monthly_totals(db_session, 2026)
    assert [(r["month"].isoformat(), r["total"], r["expenses"]) for r in rows] == [
        ("2026-06-01", 50.0, 1)
    ]


def test_sql_list_filters_and_pagination(session_factory, db_session):
    repo = SqlExpenseRepository(session_factory)
    repo.add(label="swiggy order", amount=450, predicted_category="food",
             confidence=0.92, status="auto", source="fake")
    repo.add(label="mystery thing", amount=90, predicted_category="other",
             confidence=0.4, status="needs_review", source="fake")
    repo.add(label="uber trip", amount=320, predicted_category="transport",
             confidence=0.92, status="auto", source="fake")
    items, total = repo.list(status="needs_review", category=None, limit=50, offset=0)
    assert total == 1 and items[0].label == "mystery thing"
    items, total = repo.list(status=None, category="food", limit=50, offset=0)
    assert total == 1 and items[0].label == "swiggy order"
    items, total = repo.list(status=None, category=None, limit=1, offset=1)
    assert total == 3 and [e.id for e in items] == [2]


def test_sql_set_correction_keeps_status(session_factory, db_session):
    repo = SqlExpenseRepository(session_factory)
    created = repo.add(label="mystery thing", amount=90, predicted_category="other",
                       confidence=0.4, status="needs_review", source="fake")
    updated = repo.set_correction(created.id, "food")
    assert updated.status == "needs_review"
    assert updated.corrected_category == "food"
    assert updated.effective_category == "food"
    assert repo.set_correction(9999, "food") is None
