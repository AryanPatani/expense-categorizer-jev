"""Live-call budget guard. One atomic reservation per call; denies when broke or blind."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# One statement: spend from both counters, reset the day count on a new UTC day,
# enforce both caps. Concurrent requests serialize on the single row, and each
# re-checks the WHERE clause against the newest version, so the caps hold.
# A stale :today (midnight race, clock skew) never moves the day backwards,
# so it can never reset a full day. No refunds: a failed call may still have
# been billed.
_RESERVE = text("""
UPDATE live_budget
SET total_used = total_used + 1,
    day = GREATEST(day, :today),
    day_used = CASE WHEN day >= :today THEN day_used + 1 ELSE 1 END,
    updated_at = now()
WHERE id = 1
  AND total_used < :total_cap
  AND (day IS NULL OR day < :today OR day_used < :daily_cap)
RETURNING total_used
""")


def reserve(session_factory, total_cap: int, daily_cap: int, today=None) -> bool:
    """Spend one budgeted call. True = reserved; False = cap hit, or the
    database is missing or erroring (fail closed). `today` defaults to the
    current UTC date; tests pass an explicit date to simulate skew."""
    today = today or datetime.now(timezone.utc).date()
    try:
        with session_factory.begin() as session:
            row = session.execute(
                _RESERVE, {"today": today, "total_cap": total_cap, "daily_cap": daily_cap}
            ).first()
            return row is not None
    except SQLAlchemyError:
        return False


# Same rules as _RESERVE, for n slots at once: all-or-nothing in one statement.
_RESERVE_MANY = text("""
UPDATE live_budget
SET total_used = total_used + :n,
    day = GREATEST(day, :today),
    day_used = CASE WHEN day >= :today THEN day_used + :n ELSE :n END,
    updated_at = now()
WHERE id = 1
  AND total_used + :n <= :total_cap
  AND (day IS NULL OR day < :today OR day_used + :n <= :daily_cap)
RETURNING total_used
""")


def reserve_many(session_factory, n: int, total_cap: int, daily_cap: int, today=None) -> bool:
    """Spend n budgeted calls atomically. True = all reserved; False = not
    enough room left (nothing spent), or the database is missing or erroring."""
    today = today or datetime.now(timezone.utc).date()
    try:
        with session_factory.begin() as session:
            row = session.execute(
                _RESERVE_MANY,
                {"n": n, "today": today, "total_cap": total_cap, "daily_cap": daily_cap},
            ).first()
            return row is not None
    except SQLAlchemyError:
        return False
