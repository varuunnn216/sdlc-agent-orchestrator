"""Core MCP tool implementations scoped to a working copy of /sample-app."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORKDIR = REPO_ROOT / ".work" / "sample-app"
FORBIDDEN_SEGMENTS = {".git", "node_modules"}
# Files that decide whether the tests pass. An agent that can edit them can fake a pass.
TEST_CONFIG_PREFIXES = ("package.json", "package-lock.json", "vite.config.", "vitest.", "tsconfig")
# Directory names and file-name markers Vitest's default include/exclude treat as tests.
TEST_DIR_NAMES = {"test", "tests", "__tests__"}
TEST_FILE_MARKERS = (".test.", ".spec.")
MAX_SEARCH_RESULTS = 50
MAX_SEARCH_FILE_BYTES = 500_000
INTERNAL_KEYS = {"patch_file", "test_file"}
VALID_ITEM_TYPES = ("bug", "story")
_BAD_BRANCH_CHARS = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]")
_GITHUB_REPO_RE = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _env_str(name: str, default: str = "") -> str:
    """Env var with surrounding whitespace removed; blank or unset gives `default`."""
    return os.getenv(name, "").strip() or default


@dataclass
class MCPConfig:
    """Configuration for MCP tools."""

    repo_root: Path = REPO_ROOT
    workdir: Path = DEFAULT_WORKDIR
    protect_tests: bool = False
    # Blank values (e.g. `GITHUB_REPO=` left in a .env) fall back to the defaults, and
    # stray whitespace or a trailing newline is dropped, so neither ends up in the API
    # URL, the PR base or the Authorization header.
    github_token: str = field(default_factory=lambda: _env_str("GITHUB_TOKEN"))
    github_repo: str = field(
        default_factory=lambda: _env_str("GITHUB_REPO", "varuunnn216/sdlc-agent-orchestrator")
    )
    github_base_branch: str = field(
        default_factory=lambda: _env_str("GITHUB_BASE_BRANCH", "main")
    )
    dry_run: bool = field(default_factory=lambda: _env_flag("DRY_RUN"))


def _sanitize_item(item: dict[str, Any]) -> dict[str, Any]:
    """Strip internal harness fields (patch/test paths) from a work item."""
    return {k: v for k, v in item.items() if k not in INTERNAL_KEYS}


def _load_all_items(repo_root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for filename in ("stories.json", "bugs.json"):
        path = repo_root / "backlog" / filename
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Backlog file {path} is not valid JSON (line {exc.lineno}, column {exc.colno}: "
                f"{exc.msg})."
            ) from None
        if not isinstance(data, list) or not all(isinstance(i, dict) for i in data):
            raise ValueError(f"Backlog file {path} must be a JSON list of work item objects.")
        items.extend(data)
    return items


def resolve_scoped_path(workdir: Path, rel_path: str) -> Path:
    """Resolve a relative path strictly within `workdir`, rejecting traversal."""
    if not rel_path or "\x00" in rel_path:
        raise ValueError("Invalid path: path must be a non-empty string.")

    candidate = Path(rel_path)
    if candidate.is_absolute():
        raise ValueError(f"Path traversal rejected (absolute path): {rel_path}")

    root = workdir.resolve()
    resolved = (root / candidate).resolve()

    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path traversal rejected (escapes workdir): {rel_path}") from exc

    if any(part in FORBIDDEN_SEGMENTS for part in relative.parts):
        raise ValueError(f"Access to protected directory rejected: {rel_path}")

    return resolved


def validate_branch_name(branch: str) -> str:
    """
    Return `branch` stripped of surrounding whitespace, or raise ValueError if git
    would reject it (mirrors the main `git check-ref-format --branch` rules).

    A leading `-` is rejected too, so the name can't be read as an option by
    `git checkout -B <branch>` / `git push origin <branch>`.
    """
    name = (branch or "").strip()
    problem = ""
    if not name:
        problem = "must be non-empty"
    elif name.startswith("-"):
        problem = "must not start with '-'"
    elif _BAD_BRANCH_CHARS.search(name):
        problem = "must not contain spaces, control characters or any of ~ ^ : ? * [ \\"
    elif ".." in name or "@{" in name or "//" in name or name == "@":
        problem = "must not contain '..', '@{' or '//', or be '@'"
    elif name.startswith("/") or name.endswith(("/", ".")):
        problem = "must not start or end with '/' or end with '.'"
    elif name.endswith(".lock") or any(
        part.startswith(".") or part.endswith(".lock") for part in name.split("/")
    ):
        problem = "path components must not start with '.' or end with '.lock'"
    if problem:
        raise ValueError(f"Invalid branch name {branch!r}: {problem}.")
    return name


def list_work_items(
    item_type: str | None = None,
    status: str | None = None,
    config: MCPConfig | None = None,
) -> list[dict[str, Any]]:
    """
    List backlog work items filtered by optional type ('bug'|'story') and status.

    Filters ignore case and surrounding whitespace. An unknown `item_type` (e.g.
    'bugs') raises ValueError naming the valid types, instead of matching nothing.
    """
    cfg = config or MCPConfig()
    items = _load_all_items(cfg.repo_root)

    wanted_type = (item_type or "").strip().lower()
    wanted_status = (status or "").strip().lower()
    if wanted_type and wanted_type != "all":
        if wanted_type not in VALID_ITEM_TYPES:
            valid = ", ".join(repr(t) for t in (*VALID_ITEM_TYPES, "all"))
            raise ValueError(f"Unknown work item type {item_type!r}. Valid types: {valid}.")
        items = [i for i in items if str(i.get("type") or "").lower() == wanted_type]
    if wanted_status and wanted_status != "all":
        items = [i for i in items if str(i.get("status") or "").lower() == wanted_status]

    return [_sanitize_item(i) for i in items]


def get_work_item(item_id: str, config: MCPConfig | None = None) -> dict[str, Any]:
    """Return a single backlog work item by ID (case- and whitespace-insensitive)."""
    cfg = config or MCPConfig()
    wanted = (item_id or "").strip().upper()
    if not wanted:
        raise ValueError("Work item ID must be non-empty (e.g. 'BUG-1').")
    items = _load_all_items(cfg.repo_root)
    for item in items:
        if str(item.get("id", "")).upper() == wanted:
            return _sanitize_item(item)
    known = ", ".join(str(i.get("id")) for i in items)
    raise ValueError(f"Work item not found: {item_id!r}. Known IDs: {known}")


def read_file(path: str, config: MCPConfig | None = None) -> str:
    """Read a UTF-8 file inside the working copy."""
    cfg = config or MCPConfig()
    target = resolve_scoped_path(cfg.workdir, path)
    if target.is_dir():
        raise ValueError(
            f"Cannot read {path}: it is a directory, not a file. Use list_files to see its contents."
        )
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Cannot read {path}: not a UTF-8 text file (invalid byte at offset {exc.start})."
        ) from exc


def list_files(config: MCPConfig | None = None) -> list[str]:
    """List every file in the working copy, skipping protected directories and symlinks."""
    cfg = config or MCPConfig()
    files: list[str] = []
    for folder, dirs, names in os.walk(cfg.workdir):
        dirs[:] = [d for d in dirs if d not in FORBIDDEN_SEGMENTS]
        for name in names:
            path = Path(folder) / name
            if not path.is_symlink():
                files.append(path.relative_to(cfg.workdir).as_posix())
    return sorted(files)


def search_code(query: str, config: MCPConfig | None = None) -> list[dict[str, Any]]:
    """Find lines containing `query` (literal, case-insensitive) in the working copy."""
    cfg = config or MCPConfig()
    needle = query.strip().lower()
    if not needle:
        raise ValueError("Search query must be non-empty.")
    matches: list[dict[str, Any]] = []
    for rel in list_files(cfg):
        path = cfg.workdir / rel
        if path.name == "package-lock.json" or path.stat().st_size > MAX_SEARCH_FILE_BYTES:
            continue
        for number, line in enumerate(path.read_text("utf-8", errors="ignore").splitlines(), 1):
            if needle in line.lower():
                matches.append({"path": rel, "line": number, "text": line.strip()[:200]})
                if len(matches) >= MAX_SEARCH_RESULTS:
                    return matches
    return matches


def get_diff(config: MCPConfig | None = None) -> str:
    """Return the working copy's uncommitted changes, including new files."""
    cfg = config or MCPConfig()
    _git(cfg, "add", "-N", ".")
    return _git(cfg, "diff")


def _git(cfg: MCPConfig, *args: str) -> str:
    """Run git quietly. The stdio server's stdin/stdout carry the MCP protocol, so a
    child process must never read from or print to them."""
    result = subprocess.run(
        ["git", *args],
        cwd=cfg.workdir,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"git {args[0]} failed: {result.stderr.strip()[:500]}")
    return result.stdout


def _is_protected(cfg: MCPConfig, target: Path) -> bool:
    """True for test/build config, and for test files that existed before the agent ran."""
    if target.name.startswith(TEST_CONFIG_PREFIXES):
        return True
    rel = target.relative_to(cfg.workdir.resolve()).as_posix()
    parts = rel.split("/")
    is_test = any(part in TEST_DIR_NAMES for part in parts[:-1]) or any(
        marker in target.name for marker in TEST_FILE_MARKERS
    )
    return is_test and bool(_git(cfg, "ls-tree", "--name-only", "HEAD", "--", rel).strip())


def write_file(
    path: str, content: str, config: MCPConfig | None = None
) -> dict[str, Any]:
    """Write UTF-8 content to a file inside the working copy."""
    cfg = config or MCPConfig()
    target = resolve_scoped_path(cfg.workdir, path)
    if target.is_dir():
        raise ValueError(f"Cannot write {path}: it is a directory, not a file.")
    if cfg.protect_tests and _is_protected(cfg, target):
        raise ValueError(f"Cannot write {path}: existing tests and test config are read-only.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"path": path, "bytes_written": len(content.encode("utf-8"))}


def _test_timeout() -> int:
    """TEST_TIMEOUT_S, for hosts where Vitest starts slowly. Below the MCP call timeout."""
    raw = os.getenv("TEST_TIMEOUT_S", "").strip()
    return min(int(raw), 110) if raw.isdecimal() and int(raw) > 0 else 60


TEST_TIMEOUT_S = _test_timeout()


def run_tests(config: MCPConfig | None = None, timeout: int = 60) -> dict[str, Any]:
    """Run Vitest in the working copy and return pass/fail plus combined output."""
    cfg = config or MCPConfig()
    if not cfg.workdir.exists():
        raise FileNotFoundError(f"Working copy does not exist: {cfg.workdir}")

    local_bin = str(Path.home() / ".local" / "bin")
    base_path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    clean_path = f"{local_bin}:{base_path}" if local_bin not in base_path else base_path
    env = {
        "PATH": clean_path,
        "HOME": os.environ.get("HOME", "/tmp"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "NODE_ENV": "test",
        "CI": "true",
    }

    try:
        result = subprocess.run(
            ["npm", "test"],
            cwd=cfg.workdir,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        # Report a hung test run as a normal failure so the agent can react to it
        # instead of the whole run aborting on an exception.
        partial = "\n".join(
            part.decode() if isinstance(part, bytes) else part
            for part in (exc.stdout, exc.stderr)
            if part
        ).strip()
        return {
            "passed": False,
            "returncode": None,
            "timed_out": True,
            "output": f"Test run timed out after {timeout}s.\n{partial}".strip(),
        }

    output = (result.stdout + "\n" + result.stderr).strip()
    return {
        "passed": result.returncode == 0,
        "returncode": result.returncode,
        "timed_out": False,
        "output": output,
    }


def _github_error_message(response: httpx.Response) -> str:
    """GitHub's own explanation of a failed API call, e.g. 'A pull request already exists'."""
    try:
        data = response.json()
    except ValueError:
        return response.text.strip()[:300] or response.reason_phrase or "no details"
    if not isinstance(data, dict):
        return str(data)[:300]
    message = str(data.get("message") or "no details")
    details = [
        str(e.get("message") or e.get("code") or "")
        for e in data.get("errors") or []
        if isinstance(e, dict)
    ]
    details = [d for d in details if d]
    return f"{message} ({'; '.join(details)})" if details else message


def open_pr(
    branch: str,
    title: str,
    body: str,
    dry_run: bool | None = None,
    config: MCPConfig | None = None,
) -> dict[str, Any]:
    """Open a GitHub pull request from the working copy, or simulate in dry-run mode."""
    cfg = config or MCPConfig()
    is_dry_run = cfg.dry_run if dry_run is None else dry_run

    title = (title or "").strip()
    if not title:
        raise ValueError("PR title must be non-empty.")
    if "\n" in title or "\r" in title:
        raise ValueError("PR title must be a single line; put details in the body.")
    branch = validate_branch_name(branch)

    if is_dry_run:
        return {
            "dry_run": True,
            "status": "simulated",
            "branch": branch,
            "title": title,
            "body": body,
            "pr_url": f"https://github.com/{cfg.github_repo}/pull/dry-run",
        }

    if not cfg.github_token:
        raise ValueError("GITHUB_TOKEN is required to open a real PR.")
    # Check the target before touching git, so a bad setting can't leave a branch
    # committed and pushed with no PR to show for it.
    if not _GITHUB_REPO_RE.fullmatch(cfg.github_repo):
        raise ValueError(
            f"GITHUB_REPO must be 'owner/name', got {cfg.github_repo!r}."
        )
    try:
        base_branch = validate_branch_name(cfg.github_base_branch)
    except ValueError as exc:
        raise ValueError(f"GITHUB_BASE_BRANCH is invalid: {exc}") from None
    if base_branch == branch:
        raise ValueError(
            f"PR branch {branch!r} is the same as the base branch; choose a different branch name."
        )

    # Create branch, commit changes in workdir, and push to origin if configured.
    _git(cfg, "checkout", "-B", branch)
    _git(cfg, "add", "-A")
    _git(cfg, "commit", "--allow-empty", "-m", title)
    pushed = "origin" in _git(cfg, "remote").split()
    if pushed:
        _git(cfg, "push", "-u", "origin", branch)

    response = httpx.post(
        f"https://api.github.com/repos/{cfg.github_repo}/pulls",
        headers={
            "Authorization": f"Bearer {cfg.github_token}",
            "Accept": "application/vnd.github+json",
        },
        json={"title": title, "head": branch, "base": base_branch, "body": body},
        timeout=30.0,
    )
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise ValueError(
            f"GitHub refused to open the PR ({exc.response.status_code}): "
            f"{_github_error_message(exc.response)}. Branch {branch!r} was committed"
            f"{' and pushed' if pushed else ''}; fix the problem and retry, or open the PR by hand."
        ) from None
    data = response.json()
    return {
        "dry_run": False,
        "status": "created",
        "branch": branch,
        "pr_number": data.get("number"),
        "pr_url": data.get("html_url"),
    }
