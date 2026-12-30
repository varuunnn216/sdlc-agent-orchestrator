"""Unit tests for multi-provider LLM failover, normalization, cooldowns, and demo quota protection."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from agent.llm import (
    LLMError,
    LLMResponse,
    get_llm_status,
    llm_call,
    redact_secrets,
    reset_llm_state,
)
from agent.orchestrator import RunState
from api.main import DEMO_GLOBAL_COUNTS, DEMO_IP_COUNTS, RUNS, app


@pytest.fixture(autouse=True)
def _clean_llm_state(monkeypatch):
    reset_llm_state()
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq,cerebras,gemini")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key_1234567890")
    monkeypatch.setenv("CEREBRAS_API_KEY", "csk-test-key-1234567890")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaTestKey1234567890")
    yield
    reset_llm_state()


def _openai_tool_json(tool_name: str = "read_file", path: str = "src/App.tsx") -> dict:
    return {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "arguments": json.dumps({"path": path}),
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }


def test_failover_on_429_and_503_respects_order() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "groq.com" in url:
            calls.append("groq")
            return httpx.Response(
                429,
                json={"error": {"message": "Rate limit exceeded per day (RPD)"}},
            )
        if "cerebras.ai" in url:
            calls.append("cerebras")
            return httpx.Response(503, json={"error": {"message": "Service unavailable"}})
        raise AssertionError(f"Unexpected URL: {url}")

    transport = httpx.MockTransport(handler)
    with (
        httpx.Client(transport=transport) as mock_http,
        patch(
            "agent.llm._call_gemini",
            return_value=LLMResponse(
                provider="gemini",
                model="gemini-3.6-flash",
                text="Plan ready",
                tokens_in=50,
                tokens_out=20,
            ),
        ) as gem_mock,
    ):
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=lambda _: None,
        )

    assert calls == ["groq", "cerebras", "cerebras"]
    assert gem_mock.called
    assert resp.provider == "gemini"
    assert resp.text == "Plan ready"


def test_no_failover_on_401_config_error() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(401, json={"error": {"message": "Invalid API key gsk_secret_999999"}})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_http,
        pytest.raises(LLMError) as exc_info,
    ):
        llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=lambda _: None,
        )

    assert len(calls) == 1
    assert exc_info.value.kind == "provider_config_error"
    assert exc_info.value.provider == "groq"
    assert "gsk_secret" not in exc_info.value.message


def test_long_retry_429_triggers_cooldown_without_sleeping() -> None:
    sleeps: list[float] = []
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "groq.com" in url:
            calls.append("groq")
            return httpx.Response(
                429,
                headers={"Retry-After": "700"},
                json={"error": {"message": "Too many requests"}},
            )
        calls.append("cerebras")
        return httpx.Response(200, json=_openai_tool_json())

    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=sleeps.append,
        )

    assert calls == ["groq", "cerebras"]
    assert sleeps == []
    assert resp.provider == "cerebras"
    status = get_llm_status()
    assert status["providers"]["groq"]["cooling_down_until"] is not None


def test_providers_without_keys_are_skipped(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("CEREBRAS_API_KEY", "your-cerebras-api-key-here")
    calls: list[str] = []

    with patch(
        "agent.llm._call_gemini",
        side_effect=lambda *a, **kw: (
            calls.append("gemini"),
            LLMResponse(provider="gemini", model="gemini-3.6-flash", text="ok"),
        )[1],
    ):
        resp = llm_call(messages=[{"role": "user", "content": "hi"}], sleep_fn=lambda _: None)

    assert calls == ["gemini"]
    assert resp.provider == "gemini"
    status = get_llm_status()
    assert status["providers"]["groq"]["configured"] is False
    assert status["providers"]["cerebras"]["configured"] is False
    assert status["providers"]["gemini"]["configured"] is True


def test_tool_call_normalization_across_providers() -> None:
    def groq_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_openai_tool_json("write_file", "src/cart.ts"))

    with httpx.Client(transport=httpx.MockTransport(groq_handler)) as mock_http:
        groq_resp = llm_call(
            messages=[{"role": "user", "content": "edit"}],
            tools=[{"name": "write_file", "description": "d", "input_schema": {"type": "object"}}],
            http_client=mock_http,
            sleep_fn=lambda _: None,
        )

    assert groq_resp.tool_calls[0].name == "write_file"
    assert groq_resp.tool_calls[0].args == {"path": "src/cart.ts"}

    fake_gem_resp = SimpleNamespace(
        usage_metadata=SimpleNamespace(prompt_token_count=90, candidates_token_count=15),
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(
                    parts=[
                        SimpleNamespace(
                            function_call=SimpleNamespace(
                                name="write_file",
                                args={"path": "src/cart.ts"},
                            ),
                            text=None,
                        )
                    ]
                )
            )
        ],
    )
    with patch("google.genai.Client") as client_cls:
        client_cls.return_value.models.generate_content.return_value = fake_gem_resp
        gem_resp = llm_call(
            messages=[{"role": "user", "content": "edit"}],
            preferred_provider="gemini",
            sleep_fn=lambda _: None,
        )

    assert gem_resp.tool_calls[0].name == groq_resp.tool_calls[0].name
    assert gem_resp.tool_calls[0].args == groq_resp.tool_calls[0].args


def test_quota_exhausted_does_not_consume_demo_quota_and_redacts_secrets(
    tmp_path: Path, monkeypatch
) -> None:
    RUNS.clear()
    DEMO_IP_COUNTS.clear()
    DEMO_GLOBAL_COUNTS.clear()
    monkeypatch.setenv("DEMO_MAX_RUNS_PER_IP_PER_DAY", "3")

    def fake_apply(case_id: str, workdir: Path) -> dict:
        workdir.mkdir(parents=True, exist_ok=True)
        return {"id": case_id}

    def fake_run_agent(item_id: str, config, on_event=None) -> RunState:
        detail = {
            "kind": "quota_exhausted",
            "provider": "gemini",
            "attempts": 6,
            "retry_after_s": 120,
        }
        msg = "Today's free AI capacity is used up. Please try again later."
        if on_event:
            on_event(
                {
                    "type": "done",
                    "status": "failed",
                    "error": msg,
                    "error_detail": detail,
                    "diff": "",
                    "tests_passed": False,
                }
            )
        return RunState(
            run_id="temp",
            item_id=item_id,
            status="failed",
            error=msg,
            error_detail=detail,
            provider="gemini",
        )

    client = TestClient(app)
    with (
        patch("api.main.RUNS_WORK_ROOT", tmp_path),
        patch("api.main.apply_case", side_effect=fake_apply),
        patch("api.main.run_agent", side_effect=fake_run_agent),
    ):
        res = client.post("/api/runs", json={"item_id": "BUG-1", "dry_run": True})
        assert res.status_code == 200
        run_id = res.json()["run_id"]
        import time

        for _ in range(20):
            state = client.get(f"/api/runs/{run_id}").json()
            if state["status"] == "failed":
                break
            time.sleep(0.05)

    assert state["error_detail"]["kind"] == "quota_exhausted"
    assert "RESOURCE_EXHAUSTED" not in (state["error"] or "")
    demo = client.get("/api/demo-status").json()
    assert demo["ip_remaining"] == 3

    llm_st = client.get("/api/llm/status").json()
    assert "gsk_" not in json.dumps(llm_st)
    assert redact_secrets("Bearer gsk_abc1234567890") == "[REDACTED]"


def test_429_per_minute_resource_exhausted_sleeps_and_retries_same_provider(monkeypatch) -> None:
    from agent.llm import _parse_retry_after

    per_minute_body = json.dumps(
        {
            "error": {
                "code": 429,
                "message": (
                    "Generate content requests per minute limit exceeded on Free Tier. "
                    "Please retry in 55.4594s."
                ),
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "violations": [
                            {
                                "quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
                                "quotaValue": "5",
                            }
                        ]
                    },
                    {"retryDelay": "55s"},
                ],
            }
        }
    )
    delay, is_daily = _parse_retry_after(None, per_minute_body)
    assert is_daily is False
    assert delay == pytest.approx(55.4594)

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq,gemini")
    sleeps: list[float] = []
    attempt_num = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempt_num
        attempt_num += 1
        if attempt_num == 1:
            return httpx.Response(429, text=per_minute_body)
        return httpx.Response(200, json=_openai_tool_json("read_file", "src/App.tsx"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=sleeps.append,
        )

    assert attempt_num == 2
    assert resp.provider == "groq"
    assert len(sleeps) == 1
    assert 56.0 <= sleeps[0] <= 58.0


def test_429_daily_quota_fails_over_without_sleeping() -> None:
    from agent.llm import _parse_retry_after

    daily_body = json.dumps(
        {
            "error": {
                "code": 429,
                "message": "Generate content requests per day limit exceeded on Free Tier. Please retry in 8m34s.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"},
                    {"retryDelay": "514s"},
                ],
            }
        }
    )
    delay, is_daily = _parse_retry_after(None, daily_body)
    assert is_daily is True
    assert delay == pytest.approx(514.0)


def test_token_budget_and_file_truncation() -> None:
    from agent.orchestrator import AgentConfig, resolve_token_budget
    from agent.workflow import truncate_file_output

    assert resolve_token_budget(AgentConfig(), "gemini", "gemini-3.6-flash") == 150_000
    assert resolve_token_budget(AgentConfig(), "groq", "llama-3.1-8b-instant") == 50_000

    long_file = "\n".join(f"line {i}" for i in range(400))
    truncated = truncate_file_output(long_file, max_lines=300)
    assert "100 lines omitted from 400-line file" in truncated
    assert "line 0" in truncated
    assert "line 399" in truncated


def test_ollama_provider_configuration_and_wait_s_tracking(monkeypatch) -> None:
    from agent.llm import is_provider_configured

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
    assert is_provider_configured("ollama") is True

    attempt_num = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempt_num
        attempt_num += 1
        if attempt_num == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"error": {"message": "rpm"}})
        return httpx.Response(200, json=_openai_tool_json("read_file", "src/App.tsx"))

    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=lambda _: None,
        )

    assert resp.provider == "ollama"
    assert resp.wait_s >= 2.0


_TOOL_USE_FAILED_BODY = json.dumps(
    {
        "error": {
            "message": "Failed to parse tool call arguments as JSON",
            "type": "invalid_request_error",
            "code": "tool_use_failed",
        }
    }
)
_PER_MINUTE_429_BODY = json.dumps(
    {"error": {"message": "Rate limit reached on tokens per minute (TPM). Please try again in 2s."}}
)


def test_tool_use_failed_still_retried_after_rate_limit_waits(monkeypatch) -> None:
    """Short 429 waits must not use up the retry for a malformed tool call (eval STORY-1 stop)."""
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    responses = [
        httpx.Response(429, text=_PER_MINUTE_429_BODY),
        httpx.Response(429, text=_PER_MINUTE_429_BODY),
        httpx.Response(429, text=_PER_MINUTE_429_BODY),
        httpx.Response(400, text=_TOOL_USE_FAILED_BODY),
        httpx.Response(200, json=_openai_tool_json("write_file", "src/App.tsx")),
    ]
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    with httpx.Client(transport=httpx.MockTransport(handler)) as mock_http:
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=sleeps.append,
        )

    assert responses == []
    assert resp.provider == "groq"
    assert resp.attempts == 5
    assert len(sleeps) == 4


def test_repeated_tool_use_failed_reports_provider_unavailable_not_quota(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, text=_TOOL_USE_FAILED_BODY)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_http,
        pytest.raises(LLMError) as exc_info,
    ):
        llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=lambda _s: None,
        )

    assert calls == 2
    assert exc_info.value.kind == "provider_unavailable"
    assert "tool_use_failed" in exc_info.value.message
    assert "capacity" not in exc_info.value.message


def test_exhausted_rate_limits_still_report_quota_exhausted(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text=_PER_MINUTE_429_BODY)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_http,
        pytest.raises(LLMError) as exc_info,
    ):
        llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=lambda _s: None,
        )

    assert exc_info.value.kind == "quota_exhausted"
    assert exc_info.value.attempts == 4


@pytest.mark.parametrize("raw", ["abc", "nan", "inf", "0", "-5"])
def test_invalid_short_retry_max_env_falls_back_to_default(monkeypatch, raw: str) -> None:
    """A bad LLM_SHORT_RETRY_MAX_S must not crash the 429 handler mid-run."""
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    monkeypatch.setenv("LLM_SHORT_RETRY_MAX_S", raw)
    monkeypatch.delenv("CEREBRAS_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    responses = [
        httpx.Response(429, text=_PER_MINUTE_429_BODY),
        httpx.Response(200, json=_openai_tool_json("write_file", "src/App.tsx")),
    ]
    sleeps: list[float] = []

    with httpx.Client(transport=httpx.MockTransport(lambda _r: responses.pop(0))) as mock_http:
        resp = llm_call(
            messages=[{"role": "user", "content": "hi"}],
            http_client=mock_http,
            sleep_fn=sleeps.append,
        )

    assert responses == []
    assert resp.provider == "groq"
    assert len(sleeps) == 1


def test_retry_after_header_accepts_seconds_and_http_dates() -> None:
    from datetime import UTC, datetime

    from agent.llm import _parse_retry_after, _parse_retry_after_header

    now = datetime(2026, 10, 21, 7, 27, 0, tzinfo=UTC)
    assert _parse_retry_after_header("120", now) == 120.0
    assert _parse_retry_after_header(" 1.5 ", now) == 1.5
    assert _parse_retry_after_header("Wed, 21 Oct 2026 07:28:00 GMT", now) == 60.0
    # A date already in the past means "retry now", not a negative delay.
    assert _parse_retry_after_header("Wed, 21 Oct 2026 07:00:00 GMT", now) == 0.0
    for unusable in (None, "", "soon", "-5", "nan", "inf", "Infinity"):
        assert _parse_retry_after_header(unusable, now) is None

    # An unusable header falls back to the delay in the error body.
    delay, _ = _parse_retry_after(httpx.Headers({"retry-after": "inf"}), "Please retry in 12s.")
    assert delay == 12.0


def test_provider_order_dedupes_and_reports_unknown_names(monkeypatch, caplog) -> None:
    import logging

    from agent import llm

    monkeypatch.setattr(llm, "_warned_provider_orders", set())
    monkeypatch.setenv("LLM_PROVIDER_ORDER", " Groq, gemini ,groq,,gemeni")
    with caplog.at_level(logging.WARNING, logger="agent.llm"):
        assert llm.get_provider_order() == ["groq", "gemini"]
        llm.get_provider_order()
    warnings = [r.getMessage() for r in caplog.records if "LLM_PROVIDER_ORDER" in r.getMessage()]
    assert len(warnings) == 1  # warned once per value, not on every call
    assert "'gemeni'" in warnings[0]

    # Nothing valid at all: use the defaults rather than failing later with a
    # misleading "no API keys configured" error.
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemeni")
    assert llm.get_provider_order() == list(llm.DEFAULT_PROVIDER_ORDER)
