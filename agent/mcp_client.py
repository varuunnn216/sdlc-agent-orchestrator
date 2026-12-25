"""Synchronous client for the SDLC MCP server.

The agents never import tool functions. They start `mcp_server.server` as a
subprocess, discover its tools with `tools/list`, and call them with
`tools/call` over stdio, exactly as any other MCP host would.

The MCP SDK is async, and its context managers must be entered and exited by the
same task, so the session lives in one coroutine on a background thread and
`call()` submits work to that thread's event loop.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any, Self

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_server.tools import REPO_ROOT

STARTUP_TIMEOUT_S = 30.0
CALL_TIMEOUT_S = 120.0
GITHUB_ENV = ("GITHUB_TOKEN", "GITHUB_REPO", "GITHUB_BASE_BRANCH")


class MCPToolError(Exception):
    """The server ran (or refused) the tool and reported an error."""


class MCPConnectionError(Exception):
    """The server could not be started or stopped responding."""


class MCPToolClient:
    """Context manager owning one MCP server subprocess scoped to one working copy."""

    def __init__(self, workdir: Path, dry_run: bool = True, with_github: bool = False) -> None:
        # The SDK passes only a safe subset of our environment (PATH, HOME, ...), so
        # LLM keys never reach the server. GitHub credentials are added explicitly,
        # and only for the session that publishes an approved change.
        env = {
            "SDLC_WORKDIR": str(workdir.resolve()),
            "SDLC_PROTECT_TESTS": "true",
            "DRY_RUN": "true" if dry_run else "false",
            "PYTHONPATH": str(REPO_ROOT),
        }
        if os.getenv("TEST_TIMEOUT_S"):
            env["TEST_TIMEOUT_S"] = os.environ["TEST_TIMEOUT_S"]
        if with_github:
            env.update({k: os.environ[k] for k in GITHUB_ENV if os.getenv(k)})
        self._params = StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server.server"], env=env, cwd=str(REPO_ROOT)
        )
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="mcp-client", daemon=True)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None
        self._session: ClientSession | None = None
        self._failure: BaseException | None = None
        self.tools: dict[str, dict[str, Any]] = {}

    def __enter__(self) -> Self:
        self._thread.start()
        if not self._ready.wait(STARTUP_TIMEOUT_S) or self._session is None:
            self.close()
            raise MCPConnectionError(f"MCP server did not start: {self._failure or 'timed out'}")
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        if self._loop is not None and self._stop is not None and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(timeout=10)

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as exc:  # noqa: BLE001 - reported to the calling thread
            self._failure = exc
        finally:
            self._session = None
            self._ready.set()

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        async with stdio_client(self._params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            self.tools = {
                t.name: {
                    "name": t.name,
                    "description": t.description or "",
                    "input_schema": t.inputSchema,
                }
                for t in listed.tools
            }
            self._session = session
            self._ready.set()
            await self._stop.wait()

    def schemas(self, names: tuple[str, ...]) -> list[dict[str, Any]]:
        """Return discovered tool schemas for one role's allowlist."""
        missing = [n for n in names if n not in self.tools]
        if missing:
            raise MCPConnectionError(f"MCP server does not expose: {', '.join(missing)}")
        return [self.tools[n] for n in names]

    def call(self, name: str, args: dict[str, Any] | None = None) -> Any:
        """Call a tool and return its value, raising MCPToolError on a tool error."""
        if self._session is None or self._loop is None:
            raise MCPConnectionError("MCP server is not running.")
        future = asyncio.run_coroutine_threadsafe(
            self._session.call_tool(
                name, args or {}, read_timeout_seconds=timedelta(seconds=CALL_TIMEOUT_S)
            ),
            self._loop,
        )
        try:
            result = future.result(timeout=CALL_TIMEOUT_S + 5)
        except Exception as exc:
            raise MCPConnectionError(f"MCP call '{name}' failed: {exc}") from exc

        text = "\n".join(c.text for c in result.content if c.type == "text")
        if result.isError:
            raise MCPToolError(text or f"{name} failed")
        structured = result.structuredContent
        if structured is None:
            return text
        # FastMCP wraps non-object return values (str, list) as {"result": value}.
        return structured["result"] if set(structured) == {"result"} else structured
