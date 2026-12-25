"""MCP stdio server exposing the SDLC tools.

Configured by environment, so the host that starts it decides the scope and the
caller (a model) cannot widen it:

- SDLC_WORKDIR         working copy that every file, search, test and git tool is scoped to
- SDLC_PROTECT_TESTS   refuse writes to existing tests and test config
- DRY_RUN              simulate open_pr; a caller cannot turn this off
- GITHUB_TOKEN / GITHUB_REPO / GITHUB_BASE_BRANCH   only needed for real PRs
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_server import tools

mcp = FastMCP("sdlc-agent-orchestrator", log_level="WARNING")


def _config() -> tools.MCPConfig:
    return tools.MCPConfig(
        workdir=Path(os.getenv("SDLC_WORKDIR") or tools.DEFAULT_WORKDIR),
        protect_tests=tools._env_flag("SDLC_PROTECT_TESTS"),
    )


@mcp.tool()
def list_work_items(type: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    """List backlog work items filtered by optional type ('bug'|'story') and status."""
    return tools.list_work_items(item_type=type, status=status, config=_config())


@mcp.tool()
def get_work_item(id: str) -> dict[str, Any]:
    """Get full details for a single backlog work item by ID."""
    return tools.get_work_item(item_id=id, config=_config())


@mcp.tool()
def list_files() -> list[str]:
    """List the files in the working copy."""
    return tools.list_files(config=_config())


@mcp.tool()
def search_code(query: str) -> list[dict[str, Any]]:
    """Find lines containing a literal, case-insensitive string. Returns path, line and text."""
    return tools.search_code(query=query, config=_config())


@mcp.tool()
def read_file(path: str) -> str:
    """Read a file in the working copy. Path is relative, e.g. src/App.tsx."""
    return tools.read_file(path=path, config=_config())


@mcp.tool()
def write_file(path: str, content: str) -> dict[str, Any]:
    """Create a file or replace its whole contents. Existing tests may be read-only."""
    return tools.write_file(path=path, content=content, config=_config())


@mcp.tool()
def get_diff() -> str:
    """Return the working copy's uncommitted changes as a git diff."""
    return tools.get_diff(config=_config())


@mcp.tool()
def run_tests() -> dict[str, Any]:
    """Run the Vitest suite in the working copy."""
    return tools.run_tests(config=_config(), timeout=tools.TEST_TIMEOUT_S)


@mcp.tool()
def open_pr(branch: str, title: str, body: str, dry_run: bool | None = None) -> dict[str, Any]:
    """Open a GitHub pull request, or simulate one. DRY_RUN on the server always wins."""
    config = _config()
    return tools.open_pr(
        branch=branch,
        title=title,
        body=body,
        dry_run=True if config.dry_run else dry_run,
        config=config,
    )


if __name__ == "__main__":
    mcp.run()
