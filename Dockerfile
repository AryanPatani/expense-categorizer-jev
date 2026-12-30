# API image. No secrets, no .env, no data: config arrives only as environment variables.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so this layer is cached until requirements.lock changes.
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

# Application code only: the package, migrations, config, entrypoint,
# and the one synthetic recording the keyless demo serves.
COPY expense_categorizer/ expense_categorizer/
COPY migrations/ migrations/
COPY recordings/synthetic_v2.json recordings/synthetic_v2.json
COPY alembic.ini .
COPY docker-entrypoint.sh .

RUN chmod +x docker-entrypoint.sh \
    && useradd --create-home appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# The slim image has no curl, so the health probe is plain python.
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

ENTRYPOINT ["./docker-entrypoint.sh"]
