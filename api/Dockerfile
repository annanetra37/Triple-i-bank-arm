# Build context: repository root (the API imports the sibling /engine package).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install -r api/requirements.txt
COPY engine engine
RUN pip install ./engine
COPY api api

WORKDIR /app/api
RUN useradd --create-home emt && chown -R emt /app
USER emt
EXPOSE 8000
# Railway sets $PORT. The worker and nightly services override this command.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
