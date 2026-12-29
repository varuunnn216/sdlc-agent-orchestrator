"""Tests for FastAPI endpoints, run lifecycle, and approval/rejection gates."""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from apply_case import apply_case
from fastapi.testclient import TestClient

from agent.orchestrator import RunState
from api.main import RUNS, app

client = TestClient(app)


def test_health_and_work_items() -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}

    all_items = client.get("/api/work-items").json()
    assert len(all_items) == 16

    bugs = client.get("/api/work-items?type=bug").json()
    assert len(bugs) == 6
    assert all(b["type"] == "bug" for b in bugs)

    bad = client.get("/api/work-items?type=bugs")
    assert bad.status_code == 400
    assert "Unknown work item type" in bad.json()["detail"]


def test_run_lifecycle_approve_and_reject(tmp_path: Path) -> None:
    RUNS.clear()

    def fake_apply(case_id: str, workdir: Path) -> dict:
        workdir.mkdir(parents=True, exist_ok=True)
        return {"id": case_id}

    def fake_run_agent(item_id: str, config, on_event=None) -> RunState:
        if on_event:
            on_event({"type": "plan", "plan": "1. Fix bug"})
            on_event({"type": "done", "status": "awaiting_approval", "diff": "+fixed", "tests_passed": True})
        return RunState(
            run_id="temp",
            item_id=item_id,
            status="awaiting_approval",
            plan="1. Fix bug",
            diff="+fixed",
            tests_passed=True,
        )

    def fake_approve_run(state: RunState, config) -> RunState:
        return replace(state, status="approved", pr_result={"dry_run": config.dry_run})

    def fake_reject_run(state: RunState, reason: str, config) -> RunState:
        return replace(state, status="rejected", reject_reason=reason)

    with (
        patch("api.main.RUNS_WORK_ROOT", tmp_path),
        patch("api.main.apply_case", side_effect=fake_apply),
        patch("api.main.run_agent", side_effect=fake_run_agent),
        patch("api.main.approve_run", side_effect=fake_approve_run),
        patch("api.main.reject_run", side_effect=fake_reject_run),
    ):
        start_res = client.post("/api/runs", json={"item_id": "BUG-1", "dry_run": True})
        assert start_res.status_code == 200
        run_id = start_res.json()["run_id"]

        # Wait briefly for background thread
        for _ in range(20):
            state_res = client.get(f"/api/runs/{run_id}").json()
            if state_res["status"] == "awaiting_approval":
                break
            time.sleep(0.05)

        assert state_res["status"] == "awaiting_approval"
        assert state_res["diff"] == "+fixed"

        approve_res = client.post(f"/api/runs/{run_id}/approve")
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "approved"
        assert approve_res.json()["pr_result"]["dry_run"] is True

        # Start a second run and reject it
        start_res2 = client.post("/api/runs", json={"item_id": "BUG-2", "dry_run": True})
        run_id2 = start_res2.json()["run_id"]
        for _ in range(20):
            if client.get(f"/api/runs/{run_id2}").json()["status"] == "awaiting_approval":
                break
            time.sleep(0.05)

        reject_res = client.post(f"/api/runs/{run_id2}/reject", json={"reason": "Needs cleanup"})
        assert reject_res.status_code == 200
        assert reject_res.json()["status"] == "rejected"
        assert reject_res.json()["reject_reason"] == "Needs cleanup"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", "Rejected by reviewer"), ("  \n", "Rejected by reviewer"), ("  Needs tests  ", "Needs tests")],
)
def test_reject_reason_is_stripped_and_blank_uses_default(raw: str, expected: str) -> None:
    from api.main import RejectRunRequest

    assert RejectRunRequest(reason=raw).reason == expected
    assert RejectRunRequest().reason == "Rejected by reviewer"

def test_demo_status_and_rate_limit_guardrails(tmp_path: Path, monkeypatch) -> None:
    from api.main import DEMO_GLOBAL_COUNTS, DEMO_IP_COUNTS

    RUNS.clear()
    DEMO_IP_COUNTS.clear()
    DEMO_GLOBAL_COUNTS.clear()

    monkeypatch.setenv("DEMO_MAX_RUNS_PER_IP_PER_DAY", "2")
    monkeypatch.setenv("DEMO_MAX_GLOBAL_RUNS_PER_DAY", "10")
    monkeypatch.delenv("ALLOW_REAL_PR", raising=False)

    status_res = client.get("/api/demo-status")
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["demo_mode"] is True
    assert status_data["ip_remaining"] == 2
    assert status_data["ip_limit"] == 2
    assert status_data["real_pr_enabled"] is False

    seen_dry_runs: list[bool] = []

    def fake_apply(case_id: str, workdir: Path) -> dict:
        workdir.mkdir(parents=True, exist_ok=True)
        return {"id": case_id}

    def fake_run_agent(item_id: str, config, on_event=None) -> RunState:
        seen_dry_runs.append(config.dry_run)
        if on_event:
            on_event({"type": "done", "status": "awaiting_approval", "diff": "+ok", "tests_passed": True})
        return RunState(
            run_id="temp",
            item_id=item_id,
            status="awaiting_approval",
            diff="+ok",
            tests_passed=True,
        )

    with (
        patch("api.main.RUNS_WORK_ROOT", tmp_path),
        patch("api.main.apply_case", side_effect=fake_apply),
        patch("api.main.run_agent", side_effect=fake_run_agent),
    ):
        # Even if client requests dry_run=False, backend forces dry_run=True when ALLOW_REAL_PR is unset
        r1 = client.post("/api/runs", json={"item_id": "BUG-1", "dry_run": False})
        assert r1.status_code == 200
        r2 = client.post("/api/runs", json={"item_id": "BUG-2", "dry_run": True})
        assert r2.status_code == 200

        # Third request from same IP exceeds cap of 2
        r3 = client.post("/api/runs", json={"item_id": "BUG-3", "dry_run": True})
        assert r3.status_code == 429
        assert "Daily demo run limit reached" in r3.json()["detail"]

        # Wait briefly so background threads finish
        time.sleep(0.1)
        assert seen_dry_runs == [True, True]

    after_res = client.get("/api/demo-status").json()
    assert after_res["ip_remaining"] == 0


def test_demo_limits_fall_back_on_malformed_env(monkeypatch) -> None:
    from api.main import _global_daily_limit, _ip_daily_limit

    monkeypatch.setenv("DEMO_MAX_RUNS_PER_IP_PER_DAY", "five")
    monkeypatch.setenv("DEMO_MAX_GLOBAL_RUNS_PER_DAY", " ")
    assert _ip_daily_limit() == 5
    assert _global_daily_limit() == 50

    monkeypatch.setenv("DEMO_MAX_RUNS_PER_IP_PER_DAY", " 0 ")
    monkeypatch.setenv("DEMO_MAX_GLOBAL_RUNS_PER_DAY", "12")
    assert _ip_daily_limit() == 1
    assert _global_daily_limit() == 12

    client = TestClient(app)
    monkeypatch.setenv("DEMO_MAX_RUNS_PER_IP_PER_DAY", "lots")
    resp = client.get("/api/demo-status")
    assert resp.status_code == 200


def test_paused_run_survives_an_api_restart(tmp_path: Path, monkeypatch) -> None:
    """Real graph and checkpoint: pause, forget everything in memory, then approve."""
    from agent import orchestrator
    from agent.llm import LLMResponse, NormalizedToolCall

    db = tmp_path / "checkpoints.sqlite"
    workdir = tmp_path / "run"
    apply_case("BUG-1", workdir=workdir)
    script = "test -f src/fix.ts"
    (workdir / "package.json").write_text(json.dumps({"scripts": {"test": script}}), "utf-8")
    subprocess.run(["git", "commit", "-qam", "fast test script"], cwd=workdir, check=True)

    def reply(text: str, **args: str) -> LLMResponse:
        calls = [NormalizedToolCall("1", "write_file", args)] if args else []
        return LLMResponse(provider="fake", model="fake", text=text, tool_calls=calls)

    script_iter = iter(
        [
            reply("Plan"),
            reply("", path="src/fix.ts", content="export {};\n"),
            reply("Done"),
            reply('{"verdict": "approve", "comments": []}'),
        ]
    )
    cfg = orchestrator.AgentConfig(
        workdir=workdir, checkpoint_db=db, log_dir=tmp_path / "logs", dry_run=True
    )
    state = orchestrator.run_agent("BUG-1", config=cfg, llm=lambda **_: next(script_iter))
    assert state.status == "awaiting_approval"

    RUNS.clear()
    monkeypatch.setattr("api.main.load_run", lambda rid: orchestrator.load_run(rid, db))
    assert client.get("/api/runs/unknown").status_code == 404
    body = client.get(f"/api/runs/{state.run_id}").json()
    assert body["status"] == "awaiting_approval"
    assert "fix.ts" in body["diff"]
    approved = client.post(f"/api/runs/{state.run_id}/approve")
    assert approved.status_code == 200
    assert approved.json()["pr_result"]["dry_run"] is True
    assert client.post(f"/api/runs/{state.run_id}/approve").status_code == 400


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", " yes ", "on", "On"])
def test_allow_real_pr_accepts_common_truthy_values(raw: str, monkeypatch) -> None:
    from api.main import _allow_real_pr

    monkeypatch.setenv("ALLOW_REAL_PR", raw)
    assert _allow_real_pr() is True


@pytest.mark.parametrize("raw", ["", "0", "false", "no", "off", "enabled"])
def test_allow_real_pr_falsy_values(raw: str, monkeypatch) -> None:
    from api.main import _allow_real_pr

    monkeypatch.setenv("ALLOW_REAL_PR", raw)
    assert _allow_real_pr() is False


def test_trust_proxy_on_uses_forwarded_ip(monkeypatch) -> None:
    from api.main import _client_ip

    monkeypatch.setenv("TRUST_PROXY", "on")
    monkeypatch.delenv("TRUSTED_IP_HEADER", raising=False)
    request = MagicMock()
    request.headers = {"x-forwarded-for": "203.0.113.9, 198.51.100.7"}
    request.client.host = "10.0.0.1"
    assert _client_ip(request) == "198.51.100.7"

    monkeypatch.setenv("TRUST_PROXY", "off")
    assert _client_ip(request) == "10.0.0.1"


@pytest.mark.parametrize("raw", ["", "   ", "\n"])
def test_blank_trusted_ip_header_falls_back_to_forwarded_for(raw: str, monkeypatch) -> None:
    from api.main import _client_ip

    monkeypatch.setenv("TRUST_PROXY", "on")
    monkeypatch.setenv("TRUSTED_IP_HEADER", raw)
    request = MagicMock()
    request.headers = {"x-forwarded-for": "203.0.113.9, 198.51.100.7"}
    request.client.host = "10.0.0.1"
    assert _client_ip(request) == "198.51.100.7"


def test_trusted_ip_header_ignores_case_and_whitespace(monkeypatch) -> None:
    from api.main import _client_ip

    monkeypatch.setenv("TRUST_PROXY", "on")
    monkeypatch.setenv("TRUSTED_IP_HEADER", " X-Real-IP \n")
    request = MagicMock()
    request.headers = {"x-real-ip": "198.51.100.42"}
    request.client.host = "10.0.0.1"
    assert _client_ip(request) == "198.51.100.42"

def test_start_run_normalises_item_id(tmp_path: Path, monkeypatch) -> None:
    from api.main import DEMO_GLOBAL_COUNTS, DEMO_IP_COUNTS

    RUNS.clear()
    DEMO_IP_COUNTS.clear()
    DEMO_GLOBAL_COUNTS.clear()
    monkeypatch.delenv("ALLOW_REAL_PR", raising=False)
    applied: list[str] = []
    started: list[str] = []

    def fake_apply(case_id: str, workdir: Path) -> dict:
        applied.append(case_id)
        workdir.mkdir(parents=True, exist_ok=True)
        return {"id": case_id}

    def fake_run_agent(item_id: str, config, on_event=None) -> RunState:
        started.append(item_id)
        return RunState(run_id=config.run_id, item_id=item_id, status="awaiting_approval")

    with (
        patch("api.main.RUNS_WORK_ROOT", tmp_path),
        patch("api.main.apply_case", side_effect=fake_apply),
        patch("api.main.run_agent", side_effect=fake_run_agent),
    ):
        res = client.post("/api/runs", json={"item_id": "  bug-1 ", "dry_run": True})
        assert res.status_code == 200
        body = res.json()
        assert body["item_id"] == "BUG-1"
        assert body["run_id"].startswith("bug-1-")
        assert " " not in body["run_id"]
        for _ in range(20):
            if started:
                break
            time.sleep(0.05)

    assert applied == ["BUG-1"]
    assert started == ["BUG-1"]
    assert RUNS[body["run_id"]].item_id == "BUG-1"


def test_start_run_rejects_blank_item_id_without_using_quota() -> None:
    from api.main import DEMO_GLOBAL_COUNTS, DEMO_IP_COUNTS

    DEMO_IP_COUNTS.clear()
    DEMO_GLOBAL_COUNTS.clear()
    with patch("api.main.apply_case") as mock_apply:
        for blank in ("", "   "):
            res = client.post("/api/runs", json={"item_id": blank, "dry_run": True})
            assert res.status_code == 422
            assert "item_id must be non-empty" in res.text
    mock_apply.assert_not_called()
    assert not DEMO_IP_COUNTS and not DEMO_GLOBAL_COUNTS
