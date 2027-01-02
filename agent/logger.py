"""JSON step logger with optional live event callback for SSE streaming."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_DIR = REPO_ROOT / "logs"


@dataclass
class StepLog:
    """Single logged step in an agent run."""

    step_index: int
    phase: str
    tool: str
    args: dict[str, Any]
    result: Any
    tokens_in: int = 0
    tokens_out: int = 0
    thinking_tokens: int = 0
    duration_ms: int = 0
    provider: str = ""
    model: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


_STEP_FIELDS = {f.name for f in fields(StepLog)}
_REQUIRED_STEP_FIELDS = {"step_index", "phase", "tool", "args", "result"}


def _load_saved_log(path: Path) -> tuple[list[StepLog], dict[str, Any]]:
    """Read a saved run log back, or raise ValueError naming the file and the problem.

    Unknown step keys (e.g. from a newer version) are ignored rather than crashing.
    """
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Run log {path} is not valid JSON (line {exc.lineno}, column {exc.colno}: "
            f"{exc.msg}). Fix or delete it to continue."
        ) from None
    steps = saved.get("steps", []) if isinstance(saved, dict) else None
    metadata = saved.get("metadata", {}) if isinstance(saved, dict) else None
    if (
        not isinstance(steps, list)
        or not isinstance(metadata, dict)
        or not all(isinstance(s, dict) and _REQUIRED_STEP_FIELDS <= s.keys() for s in steps)
    ):
        raise ValueError(
            f"Run log {path} is malformed: expected an object with a 'steps' list "
            f"(each with {', '.join(sorted(_REQUIRED_STEP_FIELDS))}) and a 'metadata' object. "
            "Fix or delete it to continue."
        )
    loaded = [StepLog(**{k: v for k, v in s.items() if k in _STEP_FIELDS}) for s in steps]
    return loaded, metadata


class RunLogger:
    """Collects steps for a run and persists them as JSON."""

    def __init__(
        self,
        run_id: str,
        item_id: str,
        log_dir: Path = DEFAULT_LOG_DIR,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        resume: bool = False,
    ) -> None:
        self.run_id = run_id
        self.item_id = item_id
        self.log_dir = log_dir
        self.on_event = on_event
        self.steps: list[StepLog] = []
        self.metadata: dict[str, Any] = {}
        path = log_dir / f"{run_id}.json"
        if resume and path.exists():
            self.steps, self.metadata = _load_saved_log(path)

    def record(
        self,
        phase: str,
        tool: str,
        args: dict[str, Any],
        result: Any,
        tokens_in: int = 0,
        tokens_out: int = 0,
        thinking_tokens: int = 0,
        duration_ms: int = 0,
        provider: str = "",
        model: str = "",
    ) -> StepLog:
        """Append a step, emit live event if configured, and flush JSON log."""
        step = StepLog(
            step_index=len(self.steps) + 1,
            phase=phase,
            tool=tool,
            args=args,
            result=result,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            thinking_tokens=thinking_tokens,
            duration_ms=duration_ms,
            provider=provider,
            model=model,
        )
        self.steps.append(step)
        if self.on_event is not None:
            self.on_event({"type": "step", "run_id": self.run_id, "step": asdict(step)})
        self.save()
        return step

    def set_metadata(self, **kwargs: Any) -> None:
        """Update run-level metadata and persist."""
        self.metadata.update(kwargs)
        self.save()

    def save(self) -> Path:
        """Write the run log as JSON to `logs/<run_id>.json`."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f"{self.run_id}.json"
        payload = {
            "run_id": self.run_id,
            "item_id": self.item_id,
            "metadata": self.metadata,
            "steps": [asdict(s) for s in self.steps],
        }
        # Write to a temp file and swap it in, so a crash mid-write can't leave a
        # truncated log that breaks `--resume` and run reloads after a restart.
        # The temp name is per thread so concurrent saves never replace each other's file.
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        return path
