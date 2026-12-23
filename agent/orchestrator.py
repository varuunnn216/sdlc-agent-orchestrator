"""Public entry points for running, resuming, approving, and rejecting agent runs."""

from __future__ import annotations

import argparse
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agent.config import (
    DEFAULT_CHECKPOINT_DB,
    AgentConfig,
    RunState,
    is_thinking_model,
    resolve_token_budget,
)
from agent.llm import LLMResponse, llm_call
from agent.logger import RunLogger
from agent.mcp_client import MCPToolClient
from agent.workflow import Deps, build_graph
from mcp_server.tools import MCPConfig, get_diff, get_work_item

__all__ = [
    "AgentConfig",
    "RunState",
    "approve_run",
    "is_thinking_model",
    "load_run",
    "reject_run",
    "resolve_token_budget",
    "resume_run",
    "run_agent",
]

load_dotenv()

EventSink = Callable[[dict[str, Any]], None]
_RUN_FIELDS = {f.name for f in fields(RunState)}


@contextmanager
def _checkpointer(path: Path) -> Iterator[SqliteSaver]:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    try:
        yield SqliteSaver(conn)
    finally:
        conn.close()


def _to_run_state(values: dict[str, Any]) -> RunState:
    return RunState(**{k: v for k, v in values.items() if k in _RUN_FIELDS})


def _invoke(
    payload: Any,
    run_id: str,
    item_id: str,
    cfg: AgentConfig,
    llm: Callable[..., LLMResponse] = llm_call,
    on_event: EventSink | None = None,
    publishing: bool = False,
) -> RunState:
    """Drive the graph until it finishes or pauses, and return the saved state."""

    def emit(event: dict[str, Any]) -> None:
        if on_event is not None:
            on_event({"run_id": run_id, **event})

    logger = RunLogger(run_id, item_id, log_dir=cfg.log_dir, on_event=on_event, resume=True)
    thread = {"configurable": {"thread_id": run_id}, "recursion_limit": 50}
    # Before approval the server gets no GitHub credentials and is forced to dry-run.
    mcp = MCPToolClient(
        cfg.workdir, dry_run=cfg.dry_run or not publishing, with_github=publishing
    )
    with mcp, _checkpointer(cfg.checkpoint_db) as saver:
        graph = build_graph(Deps(cfg, mcp, logger, llm, emit), saver)
        graph.invoke(payload, thread, durability="sync")
        state = _to_run_state(graph.get_state(thread).values)

    if not state.diff and cfg.workdir.exists():
        state.diff = get_diff(MCPConfig(workdir=cfg.workdir))
    logger.set_metadata(
        **{k: v for k, v in asdict(state).items() if k not in {"run_id", "item_id", "plan", "diff"}}
    )
    return state


def _finish(state: RunState, started: float, on_event: EventSink | None) -> RunState:
    state.duration_s = round(time.monotonic() - started, 2)
    if on_event is not None:
        on_event(
            {
                "type": "done",
                "run_id": state.run_id,
                "status": state.status,
                "diff": state.diff,
                "tests_passed": state.tests_passed,
                "review": state.review,
                "error": state.error,
                "error_detail": state.error_detail,
            }
        )
    return state


def run_agent(
    item_id: str,
    config: AgentConfig | None = None,
    llm: Callable[..., LLMResponse] = llm_call,
    on_event: EventSink | None = None,
) -> RunState:
    """Run plan -> code -> test -> review and pause at the approval gate."""
    cfg = config or AgentConfig()
    item_id = get_work_item(item_id)["id"]  # fail fast on an unknown ticket
    run_id = cfg.run_id or f"{item_id.lower()}-{uuid.uuid4().hex[:8]}"
    started = time.monotonic()
    initial = {
        "run_id": run_id,
        "item_id": item_id,
        "workdir": str(cfg.workdir),
        "dry_run": cfg.dry_run,
        "status": "running",
    }
    return _finish(_invoke(initial, run_id, item_id, cfg, llm, on_event), started, on_event)


def _snapshot(run_id: str, checkpoint_db: Path) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Return a run's saved values and the nodes due next ({} and () when unknown)."""
    if not checkpoint_db.exists():
        return {}, ()
    with _checkpointer(checkpoint_db) as saver:
        # Reading a checkpoint runs no node, so the graph needs no live dependencies.
        snap = build_graph(None, saver).get_state({"configurable": {"thread_id": run_id}})  # type: ignore[arg-type]
    return snap.values, snap.next


def load_run(
    run_id: str, checkpoint_db: Path = DEFAULT_CHECKPOINT_DB
) -> tuple[RunState, AgentConfig] | None:
    """Rebuild a run from its checkpoint, e.g. after a restart. None if unknown."""
    values, _ = _snapshot(run_id, checkpoint_db)
    if not values:
        return None
    state = _to_run_state(values)
    if state.status == "running":
        state.status = "interrupted"
        state.error = f"The run stopped midway. Continue it with: agent.orchestrator --resume {run_id}"
    cfg = AgentConfig(
        run_id=run_id,
        workdir=Path(values["workdir"]),
        dry_run=values["dry_run"],
        checkpoint_db=checkpoint_db,
    )
    return state, cfg


def resume_run(
    run_id: str,
    config: AgentConfig | None = None,
    llm: Callable[..., LLMResponse] = llm_call,
    on_event: EventSink | None = None,
) -> RunState:
    """Continue a run whose process died, starting at the node that did not finish."""
    db = config.checkpoint_db if config else DEFAULT_CHECKPOINT_DB
    loaded = load_run(run_id, db)
    if loaded is None:
        raise ValueError(f"No checkpoint for run: {run_id}")
    state, saved_cfg = loaded
    if state.status != "interrupted":
        raise ValueError(f"Cannot resume run in status '{state.status}'.")
    started = time.monotonic()
    result = _invoke(None, run_id, state.item_id, config or saved_cfg, llm, on_event)
    return _finish(result, started, on_event)


def _decide(state: RunState, cfg: AgentConfig, answer: dict[str, Any]) -> RunState:
    if state.status != "awaiting_approval":
        raise ValueError(f"Cannot decide on run in status '{state.status}'.")
    _, due = _snapshot(state.run_id, cfg.checkpoint_db)
    if due == ("publish",) and answer["approved"]:
        payload = None  # already approved; an earlier publish failed, so retry just that
    elif due == ("human_gate",):
        payload = Command(resume=answer)
    else:
        raise ValueError(f"Run {state.run_id} is not waiting for this decision.")
    duration = state.duration_s
    decided = _invoke(payload, state.run_id, state.item_id, cfg, publishing=answer["approved"])
    decided.duration_s = duration
    return decided


def approve_run(state: RunState, config: AgentConfig | None = None) -> RunState:
    """Approve a paused run, which opens a PR (or a dry-run PR)."""
    return _decide(state, config or AgentConfig(), {"approved": True})


def reject_run(state: RunState, reason: str, config: AgentConfig | None = None) -> RunState:
    """Reject a paused run and record why. Nothing is committed."""
    return _decide(state, config or AgentConfig(), {"approved": False, "reason": reason})


def _print_event(event: dict[str, Any]) -> None:
    if event["type"] == "node":
        print(f"[{event['node']}] attempt {event['attempt']}", flush=True)
    elif event["type"] == "step":
        print(f"    {event['step']['tool']} ({event['step']['duration_ms']} ms)", flush=True)
    elif event["type"] == "review":
        print(f"    verdict: {event['review']['verdict']}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run, resume, or decide on an agent run")
    parser.add_argument("item_id", nargs="?", help="Work item ID (e.g., BUG-1 or STORY-1)")
    parser.add_argument("--dry-run", action="store_true", help="Simulate PR creation")
    parser.add_argument("--resume", metavar="RUN_ID", help="Continue an interrupted run")
    parser.add_argument("--approve", metavar="RUN_ID", help="Approve a paused run")
    parser.add_argument("--reject", metavar="RUN_ID", help="Reject a paused run")
    parser.add_argument("--reason", default="Rejected by reviewer")
    args = parser.parse_args()

    if args.approve or args.reject:
        loaded = load_run(args.approve or args.reject)
        if loaded is None:
            parser.error("no checkpoint for that run")
        state, cfg = loaded
        cfg.dry_run = cfg.dry_run or args.dry_run
        result = approve_run(state, cfg) if args.approve else reject_run(state, args.reason, cfg)
    elif args.resume:
        result = resume_run(args.resume, on_event=_print_event)
    elif args.item_id:
        result = run_agent(
            args.item_id, config=AgentConfig(dry_run=args.dry_run), on_event=_print_event
        )
    else:
        parser.error("give an item ID, or --resume / --approve / --reject RUN_ID")

    print(f"Run {result.run_id}: {result.status}" + (f" ({result.error})" if result.error else ""))
    print(f"Tools={result.tool_calls}, Tokens={result.total_tokens}, Active={result.active_s}s")
    if result.pr_result:
        print(f"PR: {result.pr_result['pr_url']}")
    elif result.diff:
        print("\n--- DIFF ---\n" + result.diff)


if __name__ == "__main__":
    main()
