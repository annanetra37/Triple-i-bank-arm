from __future__ import annotations

import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm.exc import StaleDataError

from . import audit, monitoring
from .config import get_settings
from .db import engine
from .routers import (
    admin,
    assessment,
    audit_log,
    auth,
    documents,
    engagements,
    funding,
    library,
    portfolio,
    runs,
    tables,
    valuechain,
    workshop,
)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        d = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        for k in ("request_id", "user_id", "path", "status", "ms"):
            if hasattr(record, k):
                d[k] = getattr(record, k)
        return json.dumps(d)


_h = logging.StreamHandler()
_h.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_h], force=True)
log = logging.getLogger("emt.http")

settings = get_settings()
monitoring.init("api")
app = FastAPI(title="ESG Materiality Toolkit API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Request-Id"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    t0 = time.time()
    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    if settings.environment != "development":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    log.info("request", extra={"request_id": rid, "user_id": getattr(request.state, "user_id", None),
                               "path": f"{request.method} {request.url.path}", "status": response.status_code,
                               "ms": int((time.time() - t0) * 1000)})
    return response


@app.exception_handler(audit.ReasonRequired)
async def _reason(request, exc: audit.ReasonRequired):
    return JSONResponse(status_code=422, content={"detail": {"reason_required": exc.fields, "message": str(exc)}})


@app.exception_handler(audit.StepLocked)
async def _step(request, exc: audit.StepLocked):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(audit.EngagementLocked)
async def _locked(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(StaleDataError)
async def _stale(request, exc):
    return JSONResponse(status_code=409, content={"detail": "This record was changed by someone else. Reload and retry."})


@app.exception_handler(RequestValidationError)
async def _validation(request, exc: RequestValidationError):
    msgs = "; ".join(f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
    return JSONResponse(status_code=422, content={"detail": msgs or "Invalid input"})


@app.get("/health")
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok"}


for r in (auth, admin, library, engagements, documents, portfolio, assessment, runs, audit_log, valuechain, funding, tables, workshop):
    app.include_router(r.router)
