"""Builds the right categorizer and service from Settings (the only place that knows the options)."""
from __future__ import annotations

from .categorizer import Categorizer, FakeCategorizer, JevCategorizer
from .config import Settings
from .definitions import get_definitions
from .repository import ExpenseRepository, InMemoryExpenseRepository
from .service import CategorizationService


def build_categorizer(settings: Settings) -> Categorizer:
    if settings.categorizer_mode == "jev":
        return JevCategorizer(
            model=settings.jev_model,
            definitions=get_definitions(settings.definitions_version),
            definitions_version=settings.definitions_version,
        )
    return FakeCategorizer()


def build_service(settings: Settings, categorizer: Categorizer | None = None) -> CategorizationService:
    return CategorizationService(
        categorizer or build_categorizer(settings),
        threshold=settings.confidence_threshold,
        max_note_length=settings.max_note_length,
    )


def build_repository(settings: Settings) -> ExpenseRepository:
    """PostgreSQL when DATABASE_URL is set, otherwise the in-memory store."""
    if settings.database_url:
        from .db.session import make_session_factory  # imported here so the DB libraries stay optional
        from .repository_sql import SqlExpenseRepository

        return SqlExpenseRepository(make_session_factory(settings.database_url))
    return InMemoryExpenseRepository()
