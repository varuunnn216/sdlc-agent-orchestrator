"""Tests for scripts/reset.py (refusing workdirs that would clobber sample-app)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from reset import SAMPLE_APP, reset_workdir


@pytest.mark.parametrize(
    "workdir",
    [SAMPLE_APP, REPO_ROOT, SAMPLE_APP / "src" / "copy"],
    ids=["sample-app", "repo-root", "inside-sample-app"],
)
def test_overlapping_workdir_is_refused_without_touching_source(workdir: Path) -> None:
    before = sorted(p.name for p in SAMPLE_APP.iterdir())
    with pytest.raises(ValueError, match="Refusing to reset"):
        reset_workdir(workdir, init_git=False)
    assert sorted(p.name for p in SAMPLE_APP.iterdir()) == before


def test_separate_workdir_is_reset(tmp_path: Path) -> None:
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "stale.txt").write_text("old", encoding="utf-8")

    reset_workdir(workdir, init_git=False)

    assert not (workdir / "stale.txt").exists()
    assert (workdir / "package.json").is_file()
