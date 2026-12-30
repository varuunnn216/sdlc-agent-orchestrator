"""FastAPI endpoints and SSE stream for SDLC Agent Orchestrator."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, field_validator

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from apply_case import apply_case

from agent.llm import get_llm_status, redact_secrets
from agent.logger import DEFAULT_LOG_DIR
from agent.mcp_client import MCPConnectionError, MCPToolError
from agent.orchestrator import (
    AgentConfig,
    RunState,
    approve_run,
    load_run,
    reject_run,
    run_agent,
)
from mcp_server.tools import list_work_items

RUNS_WORK_ROOT = REPO_ROOT / ".work" / "runs"
MAX_REQUEST_BYTES = 64 * 1024  # 64 KB
IS_PROD = os.getenv("APP_ENV", "").strip().lower() == "production"

DEFAULT_ALLOWED_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def _parse_allowed_origins(raw: str | None) -> list[str]:
    """Parse ALLOWED_ORIGINS into the exact strings browsers send as `Origin`.

    A browser's Origin header never ends in '/', so a value copied from the address
    bar (`https://app.example.com/`) would never match and CORS would silently block
    the UI; trailing slashes are dropped. `*` is ignored (credentials-free wildcard
    CORS is not allowed here), and a blank value falls back to the local dev origins
    instead of blocking every origin.
    """
    origins: list[str] = []
    for part in (raw or "").split(","):
        origin = part.strip().rstrip("/")
        if origin and origin != "*" and origin not in origins:
            origins.append(origin)
    if not origins and not (raw or "").strip():
        return _parse_allowed_origins(DEFAULT_ALLOWED_ORIGINS)
    return origins


ALLOWED_ORIGINS = _parse_allowed_origins(os.getenv("ALLOWED_ORIGINS"))

app = FastAPI(
    title="SDLC Agent Orchestrator API",
    version="0.1.0",
    docs_url=None if IS_PROD else "/docs",
    redoc_url=None if IS_PROD else "/redoc",
    openapi_url=None if IS_PROD else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def security_and_size_middleware(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request body too large."},
                )
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length."})

    body = await request.body()
    if len(body) > MAX_REQUEST_BYTES:
        return JSONResponse(
            status_code=413,
            content={"detail": "Request body too large."},
        )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    ):
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


class StartRunRequest(BaseModel):
    item_id: str
    dry_run: bool = True

    @field_validator("item_id")
    @classmethod
    def _canonical_item_id(cls, value: str) -> str:
        # apply_case and get_work_item already accept " bug-1 "; normalise here too so the
        # run ID, working directory and reported item_id use the canonical "BUG-1" form.
        value = value.strip().upper()
        if not value:
            raise ValueError("item_id must be non-empty (e.g. 'BUG-1')")
        return value


DEFAULT_REJECT_REASON = "Rejected by reviewer"


class RejectRunRequest(BaseModel):
    reason: str = DEFAULT_REJECT_REASON

    @field_validator("reason")
    @classmethod
    def _reason_or_default(cls, value: str) -> str:
        # A blank reason (e.g. an empty text box in the UI) would otherwise be stored
        # as an empty reject_reason in the run state and the audit log.
        return value.strip() or DEFAULT_REJECT_REASON


@dataclass
class RunRecord:
    run_id: str
    item_id: str
    workdir: Path
    config: AgentConfig
    state: RunState
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = field(
        default_factory=list
    )
    lock: threading.Lock = field(default_factory=threading.Lock)
    decision_lock: threading.Lock = field(default_factory=threading.Lock)

    def publish(self, event: dict[str, Any]) -> None:
        with self.lock:
            self.events.append(event)
            subs = list(self.subscribers)
        for loop, queue in subs:
            loop.call_soon_threadsafe(queue.put_nowait, event)


RUNS: dict[str, RunRecord] = {}


def _get_record(run_id: str) -> RunRecord:
    """Find a run in memory, or rebuild it from its checkpoint after a restart."""
    record = RUNS.get(run_id)
    if record is not None:
        return record
    loaded = load_run(run_id)
    if loaded is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    state, cfg = loaded
    cfg.dry_run = cfg.dry_run or not _allow_real_pr()
    events: list[dict[str, Any]] = [{"type": "plan", "run_id": run_id, "plan": state.plan}]
    log_path = DEFAULT_LOG_DIR / f"{run_id}.json"
    if log_path.exists():
        steps = json.loads(log_path.read_text(encoding="utf-8"))["steps"]
        events += [{"type": "step", "run_id": run_id, "step": s} for s in steps]
    events.append({"type": "done", **asdict(state)})
    record = RunRecord(run_id, state.item_id, cfg.workdir, cfg, state, events)
    return RUNS.setdefault(run_id, record)


DEMO_USAGE_LOCK = threading.Lock()
DEMO_IP_COUNTS: dict[tuple[str, str], int] = {}
DEMO_GLOBAL_COUNTS: dict[str, int] = {}


def _today_key() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _env_limit(name: str, default: int) -> int:
    """Read a positive daily limit, falling back to `default` if unset or malformed."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        logging.getLogger("api.main").warning(
            "Ignoring invalid %s=%r; using default %d", name, raw, default
        )
        return default


def _ip_daily_limit() -> int:
    return _env_limit("DEMO_MAX_RUNS_PER_IP_PER_DAY", 5)


def _global_daily_limit() -> int:
    return _env_limit("DEMO_MAX_GLOBAL_RUNS_PER_DAY", 50)


_TRUTHY_ENV_VALUES = {"1", "true", "yes", "on"}


def _env_flag(name: str) -> bool:
    """True when env var `name` is set to 1/true/yes/on (any case), matching DRY_RUN parsing."""
    return os.getenv(name, "").strip().lower() in _TRUTHY_ENV_VALUES


def _allow_real_pr() -> bool:
    return _env_flag("ALLOW_REAL_PR")


def _client_ip(request: Request) -> str:
    if _env_flag("TRUST_PROXY"):
        # A blank `TRUSTED_IP_HEADER=` or stray whitespace would otherwise look up a
        # header that never exists, silently putting every client behind the proxy
        # into one shared rate-limit bucket.
        trusted_header = (
            os.getenv("TRUSTED_IP_HEADER", "").strip().lower() or "x-forwarded-for"
        )
        header_val = request.headers.get(trusted_header, "")
        if header_val:
            # Rightmost entry added by the trusted reverse proxy when using X-Forwarded-For
            parts = [p.strip() for p in header_val.split(",") if p.strip()]
            if parts:
                return parts[0] if trusted_header != "x-forwarded-for" else parts[-1]
    return request.client.host if request.client else "unknown"


@app.get("/api/health")
def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/api/llm/status")
def llm_status() -> dict[str, Any]:
    """Return per-provider configuration, cooldown, and daily request counts (no keys)."""
    return get_llm_status()


@app.get("/api/demo-status")
def demo_status(request: Request) -> dict[str, Any]:
    """Return remaining public demo run quota and PR guardrail status."""
    day = _today_key()
    ip = _client_ip(request)
    ip_limit = _ip_daily_limit()
    global_limit = _global_daily_limit()
    with DEMO_USAGE_LOCK:
        ip_used = DEMO_IP_COUNTS.get((day, ip), 0)
        global_used = DEMO_GLOBAL_COUNTS.get(day, 0)
    return {
        "demo_mode": True,
        "ip_remaining": max(0, ip_limit - ip_used),
        "ip_limit": ip_limit,
        "global_remaining": max(0, global_limit - global_used),
        "global_limit": global_limit,
        "real_pr_enabled": _allow_real_pr(),
    }


@app.get("/api/work-items")
def get_work_items(type: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    """Return mock backlog work items."""
    try:
        return list_work_items(item_type=type, status=status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/runs")
def start_run(request: Request, req: StartRunRequest) -> dict[str, Any]:
    """Apply a case to an isolated working copy and start the agent in a background thread."""
    day = _today_key()
    ip = _client_ip(request)
    ip_limit = _ip_daily_limit()
    global_limit = _global_daily_limit()

    with DEMO_USAGE_LOCK:
        ip_used = DEMO_IP_COUNTS.get((day, ip), 0)
        global_used = DEMO_GLOBAL_COUNTS.get(day, 0)
        if ip_used >= ip_limit or global_used >= global_limit:
            raise HTTPException(
                status_code=429,
                detail="Daily demo run limit reached. Please try again tomorrow or run locally with your own API key.",
            )

    run_id = f"{req.item_id.lower()}-{uuid.uuid4().hex[:8]}"
    workdir = RUNS_WORK_ROOT / run_id
    try:
        apply_case(req.item_id, workdir=workdir)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    with DEMO_USAGE_LOCK:
        DEMO_IP_COUNTS[(day, ip)] = DEMO_IP_COUNTS.get((day, ip), 0) + 1
        DEMO_GLOBAL_COUNTS[day] = DEMO_GLOBAL_COUNTS.get(day, 0) + 1

    effective_dry_run = True if not _allow_real_pr() else req.dry_run
    cfg = AgentConfig(run_id=run_id, workdir=workdir, dry_run=effective_dry_run)
    initial_state = RunState(run_id=run_id, item_id=req.item_id, status="running")
    record = RunRecord(
        run_id=run_id,
        item_id=req.item_id,
        workdir=workdir,
        config=cfg,
        state=initial_state,
    )
    RUNS[run_id] = record

    def _refund_demo_run() -> None:
        with DEMO_USAGE_LOCK:
            if DEMO_IP_COUNTS.get((day, ip), 0) > 0:
                DEMO_IP_COUNTS[(day, ip)] -= 1
            if DEMO_GLOBAL_COUNTS.get(day, 0) > 0:
                DEMO_GLOBAL_COUNTS[day] -= 1

    def _worker() -> None:
        try:
            final_state = run_agent(req.item_id, config=cfg, on_event=record.publish)
            record.state = final_state
            if (
                final_state.error_detail
                and final_state.error_detail.get("kind") == "quota_exhausted"
            ):
                _refund_demo_run()
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("api.main").error(
                "Run %s failed unexpectedly: %s", run_id, redact_secrets(str(exc))
            )
            record.state.status = "failed"
            record.state.error = "Agent run failed due to an internal server error."
            record.state.error_detail = {
                "kind": "internal_error",
                "provider": record.state.provider,
                "attempts": 0,
                "retry_after_s": None,
            }
            record.publish(
                {
                    "type": "done",
                    "run_id": run_id,
                    "status": "failed",
                    "error": record.state.error,
                    "error_detail": record.state.error_detail,
                    "diff": "",
                    "tests_passed": False,
                }
            )

    threading.Thread(target=_worker, daemon=True).start()
    return {"run_id": run_id, "item_id": req.item_id, "status": "running"}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    """Get current state and events for a run."""
    record = _get_record(run_id)
    return {
        **asdict(record.state),
        "events": record.events,
    }


@app.get("/api/runs/{run_id}/stream")
async def stream_run(run_id: str) -> StreamingResponse:
    """Stream live agent steps as Server-Sent Events (SSE)."""
    record = _get_record(run_id)

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    with record.lock:
        backlog = list(record.events)
        record.subscribers.append((loop, queue))

    async def event_generator():
        try:
            for ev in backlog:
                yield f"data: {json.dumps(ev)}\n\n"
                if ev.get("type") == "done":
                    return
            while True:
                ev = await queue.get()
                yield f"data: {json.dumps(ev)}\n\n"
                if ev.get("type") == "done":
                    return
        finally:
            with record.lock:
                record.subscribers = [
                    (lp, q) for (lp, q) in record.subscribers if q is not queue
                ]

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/runs/{run_id}/approve")
def approve(run_id: str) -> dict[str, Any]:
    """Explicitly approve a paused run and open a PR (or dry-run PR)."""
    record = _get_record(run_id)

    with record.decision_lock:
        try:
            updated = approve_run(record.state, config=record.config)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (MCPToolError, MCPConnectionError) as exc:
            # The approval is checkpointed, so approving again retries only the PR step.
            logging.getLogger("api.main").error(
                "Publishing %s failed: %s", run_id, redact_secrets(str(exc))
            )
            raise HTTPException(
                status_code=502, detail="Opening the PR failed. Approve again to retry."
            ) from exc
        record.state = updated
    shutil.rmtree(record.workdir, ignore_errors=True)
    return asdict(updated)


@app.post("/api/runs/{run_id}/reject")
def reject(run_id: str, req: RejectRunRequest) -> dict[str, Any]:
    """Reject a paused run and log the reason without committing."""
    record = _get_record(run_id)

    with record.decision_lock:
        try:
            updated = reject_run(record.state, reason=req.reason, config=record.config)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        record.state = updated
    shutil.rmtree(record.workdir, ignore_errors=True)
    return asdict(updated)


@app.post("/api/runs/{run_id}/cancel")
def cancel(run_id: str) -> dict[str, Any]:
    """Cancel an in-progress run safely."""
    record = _get_record(run_id)

    record.config.cancel_event.set()
    if record.state.status == "running":
        record.state.status = "cancelled"
        record.publish(
            {
                "type": "done",
                "run_id": run_id,
                "status": "cancelled",
                "diff": "",
                "tests_passed": False,
            }
        )
    shutil.rmtree(record.workdir, ignore_errors=True)
    return asdict(record.state)
