"""Run log persistence."""

import json

import pytest

from agent.logger import RunLogger


def test_steps_and_metadata_survive_resume(tmp_path):
    log = RunLogger("bug-1-abc", "BUG-1", log_dir=tmp_path)
    log.record("coder", "read_file", {"path": "src/App.tsx"}, "ok", tokens_in=10)
    log.set_metadata(provider="groq")

    resumed = RunLogger("bug-1-abc", "BUG-1", log_dir=tmp_path, resume=True)
    assert [s.tool for s in resumed.steps] == ["read_file"]
    assert resumed.metadata == {"provider": "groq"}

    resumed.record("tester", "run_tests", {}, "passed")
    assert resumed.steps[-1].step_index == 2


def test_save_replaces_the_log_without_leaving_a_temp_file(tmp_path):
    log = RunLogger("story-1-xyz", "STORY-1", log_dir=tmp_path)
    log.record("planner", "get_work_item", {"id": "STORY-1"}, {"id": "STORY-1"})
    log.record("coder", "list_files", {}, [])

    assert sorted(p.name for p in tmp_path.iterdir()) == ["story-1-xyz.json"]
    saved = json.loads((tmp_path / "story-1-xyz.json").read_text(encoding="utf-8"))
    assert len(saved["steps"]) == 2


def test_resume_ignores_unknown_step_keys(tmp_path):
    log = RunLogger("bug-2-abc", "BUG-2", log_dir=tmp_path)
    log.record("coder", "read_file", {"path": "src/App.tsx"}, "ok")
    path = tmp_path / "bug-2-abc.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["steps"][0]["cache_hit"] = True  # a field from a newer version
    path.write_text(json.dumps(saved), encoding="utf-8")

    resumed = RunLogger("bug-2-abc", "BUG-2", log_dir=tmp_path, resume=True)
    assert [s.tool for s in resumed.steps] == ["read_file"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('{"steps": [', "not valid JSON \\(line 1"),
        ("[]", "is malformed"),
        ('{"steps": {}, "metadata": {}}', "is malformed"),
        ('{"steps": [{"tool": "read_file"}], "metadata": {}}', "is malformed"),
    ],
)
def test_resume_reports_a_broken_log_with_its_path(tmp_path, content, message):
    (tmp_path / "bug-3-abc.json").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as excinfo:
        RunLogger("bug-3-abc", "BUG-3", log_dir=tmp_path, resume=True)
    assert "bug-3-abc.json" in str(excinfo.value)
