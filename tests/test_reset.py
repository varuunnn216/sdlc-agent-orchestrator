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


def test_workdir_that_is_a_file_is_refused(tmp_path: Path) -> None:
    workdir = tmp_path / "work"
    workdir.write_text("keep me", encoding="utf-8")
    with pytest.raises(ValueError, match="is not a directory"):
        reset_workdir(workdir, init_git=False)
    assert workdir.read_text(encoding="utf-8") == "keep me"


def test_workdir_that_is_a_symlink_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / "keep.txt").write_text("x", encoding="utf-8")
    link = tmp_path / "work"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic link"):
        reset_workdir(link, init_git=False)
    assert (real / "keep.txt").exists()


def test_cli_reports_bad_workdir_as_usage_error(tmp_path: Path, monkeypatch, capsys) -> None:
    import reset

    workdir = tmp_path / "work"
    workdir.write_text("", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["reset.py", "--workdir", str(workdir)])
    with pytest.raises(SystemExit) as exc:
        reset.main()
    assert exc.value.code == 2
    assert "is not a directory" in capsys.readouterr().err
