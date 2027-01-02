"""FastAPI app factory. Run locally:  uvicorn expense_categorizer.api.main:app --reload"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .. import __version__
from ..categorizer import Categorizer, CategorizerError
from ..config import Settings
from ..factory import build_demo_service, build_repository, build_service
from ..ratelimit import RateLimiter
from ..preprocessing import InvalidInput
from ..repository import ExpenseRepository
from .demo import router as demo_router
from .reports import router as reports_router
from .routes import expenses_router, router


def create_app(
    settings: Settings | None = None,
    categorizer: Categorizer | None = None,
    repo: ExpenseRepository | None = None,
    clock=None,
) -> FastAPI:
    """Everything is injectable, so tests can pass a fake model and a fresh store."""
    settings = settings or Settings.from_env()
    app = FastAPI(title="Expense Categorizer", version=__version__)
    app.state.settings = settings
    app.state.service = build_service(settings, categorizer)
    app.state.repo = repo or build_repository(settings)
    app.state.session_factory = getattr(app.state.repo, "session_factory", None)  # None = no database
    app.state.demo = build_demo_service(settings)  # frozen answers; needs only the recording file
    app.state.limiter = RateLimiter(clock) if clock else RateLimiter()
    app.include_router(router)
    app.include_router(expenses_router)
    app.include_router(reports_router)
    app.include_router(demo_router)

    @app.exception_handler(InvalidInput)
    async def invalid_input(_: Request, exc: InvalidInput):
        # Same shape as FastAPI's own validation errors, so clients handle one format.
        return JSONResponse(status_code=422, content={
            "detail": [{"loc": ["body", exc.field], "msg": str(exc), "type": "value_error"}]})

    @app.exception_handler(CategorizerError)
    async def categorizer_error(_: Request, exc: CategorizerError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    return app


app = create_app()
