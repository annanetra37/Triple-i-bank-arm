# One image for every Railway service (api, web, worker, nightly).
# Each service picks its job at start from EMT_ROLE, or else from its Railway service name.
# Build context: repository root.

FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM node:22-bookworm-slim AS node

FROM python:3.12-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Debian 13's postgresql-client is version 17: pg_dump must be at least as new as the server.
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node

WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install -r api/requirements.txt
COPY engine engine
RUN pip install ./engine
COPY api api
COPY --from=web /web/dist web/dist
COPY web/server.mjs web/server.mjs
COPY start.sh /app/start.sh

RUN useradd --create-home emt && chown -R emt /app && chmod +x /app/start.sh
USER emt
EXPOSE 8000
CMD ["/app/start.sh"]
