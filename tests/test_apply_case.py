"""Tests for scripts/apply_case.py (case lookup and seeding a clean working copy)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from apply_case import apply_case  # noqa: E402


def test_unknown_case_lists_known_ids(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"Known IDs: .*BUG-1"):
        apply_case("BUG-999", tmp_path / "work")


def test_case_id_is_normalized_and_seed_is_committed(tmp_path: Path) -> None:
    workdir = tmp_path / "work"
    item = apply_case("  bug-1 ", workdir)

    assert item["id"] == "BUG-1"
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=workdir, capture_output=True, text=True, check=True
    )
    assert status.stdout == ""
    log = subprocess.run(
        ["git", "log", "-1", "--format=%s"], cwd=workdir, capture_output=True, text=True, check=True
    )
    assert log.stdout.strip() == "seed: BUG-1"
