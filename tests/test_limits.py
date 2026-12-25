"""Time limits that can be raised for slow hosts."""

import pytest

from agent.config import AgentConfig
from agent.mcp_client import MCPToolClient
from mcp_server.tools import _test_timeout


@pytest.mark.parametrize(
    ("raw", "expected"), [("600", 600), ("", 300), ("0", 300), ("-5", 300), ("soon", 300)]
)
def test_run_limit_from_env(monkeypatch, raw, expected):
    monkeypatch.setenv("MAX_RUN_SECONDS", raw)
    assert AgentConfig().max_run_seconds == expected


@pytest.mark.parametrize(("raw", "expected"), [("90", 90), ("500", 110), ("", 60), ("x", 60)])
def test_test_timeout_from_env(monkeypatch, raw, expected):
    monkeypatch.setenv("TEST_TIMEOUT_S", raw)
    assert _test_timeout() == expected


def test_test_timeout_reaches_the_mcp_server(monkeypatch, tmp_path):
    monkeypatch.setenv("TEST_TIMEOUT_S", "110")
    assert MCPToolClient(tmp_path)._params.env["TEST_TIMEOUT_S"] == "110"
