"""Unit tests for the evaluation runner (cases loading, isolated execution, reporting)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from agent.orchestrator import RunState
from evals.run import CaseOutcome, evaluate_case, load_cases, render_report


def test_cases_jsonl_has_15_cases_with_bug6_held_out() -> None:
    cases = load_cases()
    assert len(cases) == 15
    ids = {c["id"] for c in cases}
    assert "BUG-6" not in ids
    assert sum(1 for c in cases if c["type"] == "story") == 10
    assert sum(1 for c in cases if c["type"] == "bug") == 5


def test_evaluate_case_isolated_workdir_and_report(tmp_path: Path) -> None:
    case = {"id": "BUG-1", "type": "bug", "difficulty": "easy"}
    fake_state = RunState(
        run_id="bug-1-abc",
        item_id="BUG-1",
        status="awaiting_approval",
        tests_passed=True,
        tool_calls=4,
        total_tokens=1500,
        duration_s=2.5,
    )

    with (
        patch("evals.run.run_agent", return_value=fake_state),
        patch("evals.run.run_tests", return_value={"passed": True, "returncode": 0, "output": "ok"}),
    ):
        outcome = evaluate_case(case, work_root=tmp_path, keep_workdir=False)

    assert outcome.passed is True
    assert outcome.tool_calls == 4
    assert not (tmp_path / "BUG-1").exists()  # cleaned up after eval

    fail_outcome = CaseOutcome(
        case_id="STORY-10",
        item_type="story",
        difficulty="hard",
        passed=False,
        status="failed",
        tool_calls=9,
        total_tokens=4200,
        duration_s=6.0,
        failure_reason="Tests failed after 2 retries.",
    )
    report = render_report([outcome, fail_outcome], model="claude-sonnet-4-5-20250929")
    assert "1/2 (50.0%)" in report
    assert "STORY-10" in report
    assert "Tests failed after 2 retries." in report


def test_pacer_limits_fall_back_on_invalid_env(monkeypatch) -> None:
    from evals.run import ProviderPacer

    monkeypatch.setenv("GROQ_RPM", "not-a-number")
    monkeypatch.setenv("GROQ_TPM", "12000.0")
    rpm, tpm = ProviderPacer()._limits("groq")
    assert rpm == 30
    assert tpm == 12_000


def test_pacer_limits_are_clamped_to_safe_minimums(monkeypatch) -> None:
    from evals.run import ProviderPacer

    monkeypatch.setenv("OLLAMA_RPM", "0")
    monkeypatch.setenv("OLLAMA_TPM", "10")
    assert ProviderPacer()._limits("ollama") == (1, 1000)


def test_pacer_limits_fall_back_on_infinite_env(monkeypatch) -> None:
    from evals.run import ProviderPacer

    monkeypatch.setenv("CEREBRAS_RPM", "inf")
    monkeypatch.setenv("CEREBRAS_TPM", "-inf")
    assert ProviderPacer()._limits("cerebras") == (5, 30_000)


def test_cli_rejects_non_positive_counts(capsys) -> None:
    import pytest

    from evals.run import build_arg_parser

    parser = build_arg_parser()
    cases = (
        ("--limit", "-1", "must be at least 1"),
        ("--passes", "0", "must be at least 1"),
        ("--budget", "abc", "expected a whole number"),
    )
    for flag, value, message in cases:
        with pytest.raises(SystemExit):
            parser.parse_args([flag, value])
        assert message in capsys.readouterr().err

    args = parser.parse_args(["--limit", "3", "--passes", "2", "--budget", "1"])
    assert (args.limit, args.passes, args.budget) == (3, 2, 1)


def test_evaluate_case_verifies_with_configured_test_timeout(tmp_path: Path) -> None:
    case = {"id": "BUG-1", "type": "bug", "difficulty": "easy"}
    fake_state = RunState(run_id="bug-1-abc", item_id="BUG-1", status="awaiting_approval")

    with (
        patch("evals.run.run_agent", return_value=fake_state),
        patch("evals.run.TEST_TIMEOUT_S", 95),
        patch("evals.run.run_tests", return_value={"passed": True, "output": "ok"}) as verify,
    ):
        evaluate_case(case, work_root=tmp_path)

    assert verify.call_args.kwargs["timeout"] == 95
