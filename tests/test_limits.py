"""Time limits that can be raised for slow hosts."""

import pytest

from agent.config import AgentConfig, resolve_token_budget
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


@pytest.mark.parametrize("raw", ["", "0", "-100", "lots", "1e5"])
def test_bad_token_budget_env_falls_back_to_default(monkeypatch, raw):
    monkeypatch.setenv("MAX_TOKENS_PER_RUN", raw)
    monkeypatch.setenv("GROQ_MAX_TOKENS_PER_RUN", raw)
    assert resolve_token_budget(AgentConfig(), "groq", "llama-3.1-8b-instant") == 50_000


def test_token_budget_prefers_valid_provider_then_global_env(monkeypatch):
    monkeypatch.setenv("MAX_TOKENS_PER_RUN", "80000")
    monkeypatch.setenv("GROQ_MAX_TOKENS_PER_RUN", "20000")
    assert resolve_token_budget(AgentConfig(), "groq", "llama-3.1-8b-instant") == 20_000
    monkeypatch.setenv("GROQ_MAX_TOKENS_PER_RUN", "oops")
    assert resolve_token_budget(AgentConfig(), "groq", "llama-3.1-8b-instant") == 80_000


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", True), ("true", True), ("on", True), ("0", False), ("No", False), (" off ", False)],
)
def test_context_compaction_switch(monkeypatch, raw, expected):
    monkeypatch.setenv("CONTEXT_COMPACTION", raw)
    assert AgentConfig().context_compaction is expected
