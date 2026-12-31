"""Unit tests for the evaluation runner (cases loading, isolated execution, reporting)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from agent.orchestrator import RunState
from evals.run import (
    CaseOutcome,
    _load_progress,
    _save_progress,
    evaluate_case,
    load_cases,
    render_report,
)


def test_cases_jsonl_has_15_cases_with_bug6_held_out() -> None:
    cases = load_cases()
    assert len(cases) == 15
    ids = {c["id"] for c in cases}
    assert "BUG-6" not in ids
    assert sum(1 for c in cases if c["type"] == "story") == 10
    assert sum(1 for c in cases if c["type"] == "bug") == 5


def test_load_cases_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "cases.jsonl"
    path.write_text(
        '{"id": "BUG-1", "type": "bug", "difficulty": "easy"}\n\n   \n'
        '{"id": "STORY-1", "type": "story", "difficulty": "easy"}\n',
        encoding="utf-8",
    )
    assert [c["id"] for c in load_cases(path)] == ["BUG-1", "STORY-1"]


@pytest.mark.parametrize(
    ("bad_line", "message"),
    [
        ('{"id": "BUG-1", "type": "bug",', r"cases\.jsonl:2: invalid JSON"),
        ('["BUG-1", "bug", "easy"]', r"cases\.jsonl:2: expected a JSON object"),
        ('{"id": "BUG-1", "type": "bug"}', r"cases\.jsonl:2: case is missing difficulty"),
        ('{"id": " ", "difficulty": "easy"}', r"cases\.jsonl:2: case is missing id, type"),
    ],
)
def test_load_cases_reports_bad_line(tmp_path: Path, bad_line: str, message: str) -> None:
    path = tmp_path / "cases.jsonl"
    path.write_text(
        '{"id": "STORY-1", "type": "story", "difficulty": "easy"}\n' + bad_line + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=message):
        load_cases(path)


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


def _outcome(case_id: str) -> CaseOutcome:
    return CaseOutcome(
        case_id=case_id,
        item_type="bug",
        difficulty="easy",
        passed=True,
        status="awaiting_approval",
        tool_calls=3,
        total_tokens=900,
        duration_s=1.0,
    )


def test_progress_round_trips_and_leaves_no_temp_files(tmp_path: Path) -> None:
    progress = tmp_path / "results" / "progress.json"
    _save_progress([_outcome("BUG-1"), _outcome("STORY-2")], progress)

    assert [o.case_id for o in _load_progress(progress)] == ["BUG-1", "STORY-2"]
    assert [p.name for p in progress.parent.iterdir()] == ["progress.json"]


def test_interrupted_progress_save_keeps_previous_file(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    _save_progress([_outcome("BUG-1")], progress)

    with (
        patch("evals.run.os.replace", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        _save_progress([_outcome("BUG-1"), _outcome("BUG-2")], progress)

    assert [o.case_id for o in _load_progress(progress)] == ["BUG-1"]
    assert [p.name for p in tmp_path.iterdir()] == ["progress.json"]


def test_single_case_uses_backlog_spelling_of_id() -> None:
    from evals.run import single_case

    assert single_case(" bug-6 ") == {"id": "BUG-6", "type": "smoke", "difficulty": "held-out"}
    assert single_case("story-2")["id"] == "STORY-2"


def test_cli_rejects_unknown_case_before_running(monkeypatch, capsys) -> None:
    import evals.run as run

    monkeypatch.setattr("sys.argv", ["run.py", "--case", "BUG-99"])
    with patch.object(run, "evaluate_case") as evaluate, pytest.raises(SystemExit) as exc:
        run.main()
    assert exc.value.code == 2
    assert "--case: Work item not found: 'BUG-99'" in capsys.readouterr().err
    evaluate.assert_not_called()


def test_load_progress_ignores_unknown_keys(tmp_path: Path) -> None:
    import json

    path = tmp_path / "progress.json"
    row = {
        "case_id": "BUG-1", "item_type": "bug", "difficulty": "easy", "passed": True,
        "status": "awaiting_approval", "tool_calls": 3, "total_tokens": 100,
        "duration_s": 1.0, "added_in_a_later_version": 7,
    }
    path.write_text(json.dumps([row]), encoding="utf-8")
    [outcome] = _load_progress(path)
    assert outcome.case_id == "BUG-1" and outcome.passed


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('[{"case_id": "BUG-1"', "invalid JSON"),
        ('{"case_id": "BUG-1"}', "expected a JSON list"),
        ('["BUG-1"]', "entry 0 is not an object"),
        ('[{"case_id": "BUG-1", "passed": true}]', "entry 0 is missing difficulty, duration_s"),
    ],
)
def test_load_progress_reports_bad_file(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "progress.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="progress.json") as exc:
        _load_progress(path)
    assert message in str(exc.value)
    assert "--resume" in str(exc.value)
