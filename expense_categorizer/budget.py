"""Live-call budget guard. One atomic reservation per call; denies when broke or blind."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

# One statement: spend from both counters, reset the day count on a new UTC day,
# enforce both caps. Concurrent requests serialize on the single row, and each
# re-checks the WHERE clause against the newest version, so the caps hold.
# No refunds: a failed call may still have been billed.
_RESERVE = text("""
UPDATE live_budget
SET total_used = total_used + 1,
    day = :today,
    day_used = CASE WHEN day IS NOT DISTINCT FROM :today THEN day_used + 1 ELSE 1 END,
    updated_at = now()
WHERE id = 1
  AND total_used < :total_cap
  AND (day IS DISTINCT FROM :today OR day_used < :daily_cap)
RETURNING total_used
""")


def reserve(session_factory, total_cap: int, daily_cap: int) -> bool:
    """Spend one budgeted call. True = reserved; False = cap hit, or the
    database is missing or erroring (fail closed)."""
    today = datetime.now(timezone.utc).date()
    try:
        with session_factory.begin() as session:
            row = session.execute(
                _RESERVE, {"today": today, "total_cap": total_cap, "daily_cap": daily_cap}
            ).first()
            return row is not None
    except SQLAlchemyError:
        return False
