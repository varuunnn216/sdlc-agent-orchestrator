"""Run configuration, run state, and budget helpers shared by the agent workflow."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.logger import DEFAULT_LOG_DIR
from mcp_server.tools import DEFAULT_WORKDIR, REPO_ROOT

DEFAULT_CHECKPOINT_DB = REPO_ROOT / ".work" / "checkpoints.sqlite"


def _positive_int_env(name: str, default: int | None) -> int | None:
    """Read a positive integer from the environment, or fall back to the default."""
    raw = os.getenv(name, "").strip()
    return int(raw) if raw.isdecimal() and int(raw) > 0 else default


@dataclass
class AgentConfig:
    """Configuration and safety budgets for an agent run."""

    provider: str = ""  # preferred provider; empty means LLM_PROVIDER_ORDER decides
    run_id: str = ""  # generated when empty
    max_tool_calls: int = 25
    max_tokens_per_run: int | None = None
    max_test_retries: int = 2
    max_review_retries: int = 1
    max_run_seconds: int = field(
        default_factory=lambda: _positive_int_env("MAX_RUN_SECONDS", 300)
    )
    context_compaction: bool = field(
        default_factory=lambda: os.getenv("CONTEXT_COMPACTION", "true").strip().lower()
        not in {"0", "false", "no", "off"}
    )
    workdir: Path = DEFAULT_WORKDIR
    log_dir: Path = DEFAULT_LOG_DIR
    checkpoint_db: Path = DEFAULT_CHECKPOINT_DB
    dry_run: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)


@dataclass
class RunState:
    """Public result and approval state of a single agent run."""

    run_id: str
    item_id: str
    # running | awaiting_approval | approved | rejected | failed | budget_exceeded
    # | cancelled | interrupted
    status: str
    plan: str = ""
    diff: str = ""
    tests_passed: bool = False
    test_failures: int = 0
    review: dict[str, Any] | None = None
    review_rejections: int = 0
    tool_calls: int = 0
    total_tokens: int = 0
    thinking_tokens: int = 0
    duration_s: float = 0.0
    active_s: float = 0.0
    wait_s: float = 0.0
    pr_result: dict[str, Any] | None = None
    reject_reason: str | None = None
    error: str | None = None
    provider: str = ""
    model: str = ""
    error_detail: dict[str, Any] | None = None


_THINKING_MODEL_PREFIXES = (
    "gemini-3",
    "gemini-2.5",
    "openai/gpt-oss",
    "gpt-oss",
    "qwen/qwen3",
    "qwen3",
    "o1",
    "o3",
)


def is_thinking_model(model: str) -> bool:
    """Return True if the model emits reasoning/thinking tokens."""
    lower = model.strip().lower()
    return any(p in lower for p in _THINKING_MODEL_PREFIXES)


def resolve_token_budget(cfg: AgentConfig, provider: str = "", model: str = "") -> int:
    """Resolve max_tokens_per_run from explicit config, env, or model defaults."""
    if cfg.max_tokens_per_run is not None:
        return cfg.max_tokens_per_run
    # Blank, zero, negative or non-numeric values are ignored rather than crashing the
    # budget check (or ending every run on its first step with a budget of 0).
    if provider:
        per_provider = _positive_int_env(f"{provider.upper()}_MAX_TOKENS_PER_RUN", None)
        if per_provider is not None:
            return per_provider
    global_budget = _positive_int_env("MAX_TOKENS_PER_RUN", None)
    if global_budget is not None:
        return global_budget
    return 150_000 if is_thinking_model(model) else 50_000
