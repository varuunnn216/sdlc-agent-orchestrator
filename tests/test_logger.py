"""Run log persistence."""

import json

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
