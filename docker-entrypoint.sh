#!/bin/sh
# Container startup: migrate first, then serve. `set -e` stops the container
# if the migration fails, so the API never serves against an old schema.
set -e
alembic upgrade head
exec uvicorn expense_categorizer.api.main:app --host 0.0.0.0 --port 8000
