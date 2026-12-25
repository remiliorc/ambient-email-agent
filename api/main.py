"""FastAPI backend for the ambient email agent web UI.

    uvicorn api.main:app --port 8000          # DEMO_MODE=1 for the scripted model
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import settings
from .runner import TERMINAL, AgentRunner, ThreadLimitError, sse_format, wait_for
from .security import BodySizeLimitMiddleware, RateLimiter, RateLimitMiddleware, SecurityHeadersMiddleware

log = logging.getLogger("email_agent.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
runner = AgentRunner()
limiter = RateLimiter(settings.RATE_LIMIT_PER_MINUTE)

app = FastAPI(
    title="Ambient email agent API",
    version="1.0.0",
    docs_url=None if settings.DEMO_MODE else "/api/docs",
    redoc_url=None,
    openapi_url=None if settings.DEMO_MODE else "/api/openapi.json",
)
# Order: the last added runs first (outermost)
app.add_middleware(CORSMiddleware, allow_origins=[settings.WEB_ORIGIN], allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Last-Event-ID"], max_age=600)
app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)
app.add_middleware(RateLimitMiddleware, limiter=limiter, trust_proxy=settings.TRUST_PROXY)
app.add_middleware(SecurityHeadersMiddleware)


# ------------------------------------------------------------------ error handling (no stack traces)
@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    return JSONResponse({"detail": exc.detail if isinstance(exc.detail, str) else "Error"},
                        status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"loc": [str(p) for p in e.get("loc", [])], "msg": e.get("msg", "invalid")} for e in exc.errors()]
    return JSONResponse({"detail": "Invalid request", "errors": errors[:20]}, status_code=422)


@app.exception_handler(Exception)
async def unhandled_error(_: Request, exc: Exception):
    log.exception("unhandled error", exc_info=exc)
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


# ------------------------------------------------------------------ models
Text = Annotated[str, Field(max_length=5000)]
EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


class EmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)
    from_: str = Field(alias="from", min_length=3, max_length=200)
    to: str = Field(default="user@example.com", max_length=200)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("from_")
    @classmethod
    def has_address(cls, v: str) -> str:
        m = re.search(r"<([^>]+)>", v)
        if not EMAIL_RE.match(m.group(1) if m else v):
            raise ValueError("must be an email address, optionally as 'Name <address>'")
        return v


class CreateThreadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email_index: int | None = Field(default=None, ge=0, le=10_000)
    email: EmailIn | None = None

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.email_index is None) == (self.email is None):
            raise ValueError("provide exactly one of email_index or email")
        return self


EditValue = str | int | list[Annotated[str, Field(max_length=200)]]


class ResumeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["accept", "edit", "ignore", "response"]
    # id of the 'interrupt' event being answered; when given, a stale or repeated answer gets 409
    # instead of being applied to the next interrupt
    interrupt_id: int | None = Field(default=None, ge=0, le=100_000)
    args: Text | dict[Annotated[str, Field(max_length=50)], EditValue] | None = None

    @field_validator("args")
    @classmethod
    def bounded(cls, v):
        if isinstance(v, dict):
            if len(v) > 10:
                raise ValueError("too many fields")
            for value in v.values():
                if isinstance(value, str) and len(value) > 5000:
                    raise ValueError("value too long")
                if isinstance(value, list) and len(value) > 20:
                    raise ValueError("too many items")
        return v


def thread_or_404(thread_id: str):
    try:
        parsed = uuid.UUID(thread_id)
    except ValueError:
        parsed = None
    if parsed is None or parsed.version != 4 or str(parsed) != thread_id.lower():
        raise HTTPException(422, "Invalid thread id")
    rec = runner.get(str(parsed))
    if rec is None:
        raise HTTPException(404, "Thread not found")
    return rec


ThreadId = Annotated[str, Path(min_length=36, max_length=36)]


# ------------------------------------------------------------------ helpers
def read_json_list(name: str) -> list:
    path = settings.DATA_DIR / name
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def load_inbox() -> list[dict]:
    try:
        data = json.loads(settings.INBOX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.exception("could not read inbox")
        return []
    return [e for e in data if isinstance(e, dict)]


def coerce_edit(pending: dict, edits: dict) -> dict:
    """Validate edited action args against the proposed ones and coerce them to the same types."""
    original = pending.get("args") or {}
    if not edits:
        raise HTTPException(422, "Edit needs at least one field")
    out: dict[str, Any] = {}
    for key, value in edits.items():
        if key not in original:
            raise HTTPException(422, f"Unknown field: {key}")
        ref = original[key]
        if isinstance(ref, list):
            items = value if isinstance(value, list) else [s for s in str(value).split(",")]
            items = [str(s).strip() for s in items if str(s).strip()]
            if not items:
                raise HTTPException(422, f"{key} cannot be empty")
            out[key] = items
        elif isinstance(ref, int) and not isinstance(ref, bool):
            try:
                out[key] = int(value)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{key} must be a number") from None
            if not 5 <= out[key] <= 480:
                raise HTTPException(422, f"{key} out of range")
        else:
            if isinstance(value, list):
                raise HTTPException(422, f"{key} must be text")
            out[key] = str(value)
    if "day" in out and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", out["day"]):
        raise HTTPException(422, "day must be YYYY-MM-DD")
    if "start_time" in out and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", out["start_time"]):
        raise HTTPException(422, "start_time must be HH:MM")
    for addr in out.get("attendees", []) + ([out["to"]] if "to" in out else []):
        if not EMAIL_RE.match(addr):
            raise HTTPException(422, "invalid email address")
    return out


# ------------------------------------------------------------------ routes
@app.get("/api/health")
def health():
    return {"status": "ok", "demo_mode": settings.DEMO_MODE, "user_name": settings.USER_NAME}


@app.get("/api/inbox")
def inbox():
    latest = runner.latest_by_index()
    out = []
    for i, e in enumerate(load_inbox()):
        rec = latest.get(i)
        out.append({
            "index": i, "id": e.get("id"), "from": e.get("from"), "to": e.get("to"),
            "subject": e.get("subject"), "body": e.get("body"),
            "last_run": None if rec is None else {"thread_id": rec.id, "status": rec.status,
                                                  "classification": rec.classification},
        })
    return {"emails": out}


@app.post("/api/threads", status_code=201)
def create_thread(body: CreateThreadIn):
    if body.email is not None:
        email = body.email.model_dump(by_alias=True)
        index = None
    else:
        emails = load_inbox()
        if body.email_index >= len(emails):
            raise HTTPException(404, "Email not found")
        index = body.email_index
        email = emails[index]
    try:
        rec = runner.create(email, index)
    except ThreadLimitError:
        raise HTTPException(429, "Too many active threads, try again later") from None
    return {"thread_id": rec.id}


@app.get("/api/threads/{thread_id}")
def get_thread(thread_id: ThreadId):
    return runner.state(thread_or_404(thread_id))


@app.get("/api/threads/{thread_id}/events")
async def thread_events(request: Request, thread_id: ThreadId,
                        after: Annotated[int, Query(ge=-1, le=100_000)] = -1):
    rec = thread_or_404(thread_id)
    last_id = request.headers.get("last-event-id")
    if last_id and last_id.isdigit():
        after = max(after, int(last_id))

    async def stream():
        loop = asyncio.get_running_loop()
        changed = asyncio.Event()
        sub = (loop, changed)
        rec.subscribers.add(sub)
        started = time.monotonic()
        index = after + 1
        try:
            yield "retry: 2000\n\n"
            while True:
                changed.clear()
                events, status = runner.snapshot(rec, index)
                for event in events:
                    yield sse_format(event)
                index += len(events)
                if status in TERMINAL:
                    yield "event: end\ndata: {}\n\n"
                    return
                if time.monotonic() - started > settings.SSE_MAX_SECONDS or await request.is_disconnected():
                    return
                if not await wait_for(changed, settings.SSE_KEEPALIVE_SECONDS):
                    yield ": keepalive\n\n"
        finally:
            rec.subscribers.discard(sub)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@app.post("/api/threads/{thread_id}/resume")
def resume_thread(thread_id: ThreadId, body: ResumeIn):
    rec = thread_or_404(thread_id)
    pending = rec.pending
    if rec.status != "waiting" or pending is None:
        raise HTTPException(409, "Thread is not waiting for a decision")
    if body.interrupt_id is not None and body.interrupt_id != rec.pending_id:
        raise HTTPException(409, "This decision was already answered")
    if body.type not in pending.get("allowed", []):
        raise HTTPException(422, f"'{body.type}' is not allowed here")
    answer: dict[str, Any] = {"type": body.type}
    if body.type == "edit":
        if not isinstance(body.args, dict):
            raise HTTPException(422, "Edit needs the changed fields as an object")
        answer["args"] = coerce_edit(pending, body.args)
    elif body.type == "response":
        if not isinstance(body.args, str) or not body.args.strip():
            raise HTTPException(422, "A response needs some text")
        answer["args"] = body.args.strip()
    if not runner.resume(rec, answer, expected=pending):
        raise HTTPException(409, "Thread is not waiting for a decision")
    return {"thread_id": rec.id, "status": "running"}


@app.get("/api/memory")
def memory():
    from src.email_agent.memory import DEFAULTS

    return {"profiles": runner.memory(), "defaults": DEFAULTS}


@app.get("/api/outbox")
def outbox():
    return {"emails": read_json_list("outbox.json")}


@app.get("/api/calendar")
def calendar():
    return {"events": read_json_list("calendar.json")}


@app.get("/api/evals")
def evals():
    path = settings.EVALS_RESULTS_PATH
    if not path.exists():
        raise HTTPException(404, "No eval results yet. Run: python -m evals.run_evals --json evals/results.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(500, "Eval results file is not valid JSON") from None


@app.post("/api/reset")
def reset():
    if not settings.DEMO_MODE:
        raise HTTPException(403, "Reset is only available in DEMO_MODE")
    if runner.any_running():
        raise HTTPException(409, "Wait for running threads to finish")
    runner.reset()
    return {"status": "reset"}
