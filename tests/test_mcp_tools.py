"""Unit tests for MCP tools, focusing on path scoping, backlog access, and dry-run PRs."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mcp_server.tools import (
    MCPConfig,
    get_work_item,
    list_work_items,
    open_pr,
    read_file,
    resolve_scoped_path,
    run_tests,
    search_code,
    validate_branch_name,
    write_file,
)


@pytest.fixture()
def scoped_config(tmp_path: Path) -> MCPConfig:
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    (workdir / "src").mkdir()
    (workdir / "src" / "App.tsx").write_text("export default function App() {}", encoding="utf-8")
    return MCPConfig(workdir=workdir, dry_run=True)


def test_list_and_get_work_items() -> None:
    all_items = list_work_items()
    assert len(all_items) == 16

    bugs = list_work_items(item_type="bug", status="open")
    assert len(bugs) == 6
    assert all(b["type"] == "bug" for b in bugs)
    assert all("patch_file" not in b for b in bugs)

    stories = list_work_items(item_type="story")
    assert len(stories) == 10
    assert all("test_file" not in s for s in stories)

    item = get_work_item("BUG-1")
    assert item["id"] == "BUG-1"
    assert "patch_file" not in item


def test_list_work_items_normalises_filters_and_rejects_unknown_type() -> None:
    assert len(list_work_items(item_type=" Bug ", status=" OPEN ")) == 6
    assert len(list_work_items(item_type="ALL")) == 16

    with pytest.raises(ValueError, match="Unknown work item type 'bugs'.*'bug', 'story', 'all'"):
        list_work_items(item_type="bugs")

    with pytest.raises(ValueError, match="Work item not found"):
        get_work_item("NOPE-999")


@pytest.mark.parametrize("raw", ["bug-2", " BUG-2 ", "Bug-2\n"])
def test_get_work_item_normalizes_id(raw: str) -> None:
    assert get_work_item(raw)["id"] == "BUG-2"


@pytest.mark.parametrize("raw", ["", "   ", None])
def test_get_work_item_rejects_blank_id(raw) -> None:
    with pytest.raises(ValueError, match="must be non-empty"):
        get_work_item(raw)


def test_get_work_item_not_found_lists_known_ids() -> None:
    with pytest.raises(ValueError, match="Known IDs:") as excinfo:
        get_work_item("BUG-99")
    assert "BUG-1" in str(excinfo.value)
    assert "STORY-10" in str(excinfo.value)


def test_read_and_write_file_within_scope(scoped_config: MCPConfig) -> None:
    content = read_file("src/App.tsx", config=scoped_config)
    assert "function App" in content

    res = write_file("src/utils/newHelper.ts", "export const x = 1;\n", config=scoped_config)
    assert res["bytes_written"] == 20
    assert read_file("src/utils/newHelper.ts", config=scoped_config) == "export const x = 1;\n"


def test_read_non_utf8_file_reports_clear_error(scoped_config: MCPConfig) -> None:
    (scoped_config.workdir / "src" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff")
    with pytest.raises(ValueError, match=r"Cannot read src/logo.png: not a UTF-8 text file"):
        read_file("src/logo.png", config=scoped_config)


@pytest.mark.parametrize("dir_path", [".", "src", "src/"])
def test_read_file_rejects_directory_target(scoped_config: MCPConfig, dir_path: str) -> None:
    with pytest.raises(ValueError, match="is a directory, not a file"):
        read_file(dir_path, config=scoped_config)


def test_read_missing_file_still_reports_not_found(scoped_config: MCPConfig) -> None:
    with pytest.raises(FileNotFoundError, match="File not found: src/Missing.tsx"):
        read_file("src/Missing.tsx", config=scoped_config)


@pytest.mark.parametrize("dir_path", [".", "src"])
def test_write_file_rejects_directory_target(scoped_config: MCPConfig, dir_path: str) -> None:
    with pytest.raises(ValueError, match="is a directory"):
        write_file(dir_path, "x", config=scoped_config)
    assert (scoped_config.workdir / "src" / "App.tsx").exists()


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "../secret.txt",
        "src/../../outside.txt",
        "/etc/passwd",
        "src/\x00evil.ts",
        ".git/config",
        "node_modules/pkg/index.js",
    ],
)
def test_path_traversal_and_protected_dirs_rejected(
    scoped_config: MCPConfig, bad_path: str
) -> None:
    with pytest.raises(ValueError):
        resolve_scoped_path(scoped_config.workdir, bad_path)

    with pytest.raises(ValueError):
        read_file(bad_path, config=scoped_config)

    with pytest.raises(ValueError):
        write_file(bad_path, "malicious", config=scoped_config)


def test_symlink_escape_rejected(scoped_config: MCPConfig, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    link_path = scoped_config.workdir / "src" / "escape.txt"
    os.symlink(outside, link_path)

    with pytest.raises(ValueError, match="Path traversal rejected"):
        read_file("src/escape.txt", config=scoped_config)

    with pytest.raises(ValueError, match="Path traversal rejected"):
        write_file("src/escape.txt", "overwrite", config=scoped_config)


def test_run_tests_pass_and_fail(scoped_config: MCPConfig) -> None:
    with patch("mcp_server.tools.subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(
            args=["npm", "test"], returncode=0, stdout="7 passed", stderr=""
        )
        res = run_tests(config=scoped_config)
        assert res["passed"] is True
        assert "7 passed" in res["output"]

        mock_run.return_value = subprocess.CompletedProcess(
            args=["npm", "test"], returncode=1, stdout="1 failed", stderr="err"
        )
        res = run_tests(config=scoped_config)
        assert res["passed"] is False
        assert "1 failed" in res["output"]


def test_run_tests_timeout_reported_as_failure(scoped_config: MCPConfig) -> None:
    with patch("mcp_server.tools.subprocess.run") as mock_run:
        mock_run.side_effect = subprocess.TimeoutExpired(
            cmd=["npm", "test"], timeout=5, output="RUN  v1.6.0", stderr=None
        )
        res = run_tests(config=scoped_config, timeout=5)
    assert res["passed"] is False
    assert res["timed_out"] is True
    assert res["returncode"] is None
    assert "timed out after 5s" in res["output"]
    assert "RUN  v1.6.0" in res["output"]


def test_open_pr_dry_run_and_real_api(scoped_config: MCPConfig) -> None:
    dry = open_pr(
        branch="fix/bug-1",
        title="Fix BUG-1",
        body="Fixes subtotal",
        dry_run=True,
        config=scoped_config,
    )
    assert dry["dry_run"] is True
    assert dry["status"] == "simulated"
    assert dry["branch"] == "fix/bug-1"

    no_token_cfg = MCPConfig(workdir=scoped_config.workdir, github_token="", dry_run=False)
    with pytest.raises(ValueError, match="GITHUB_TOKEN"):
        open_pr("fix/bug-1", "Fix BUG-1", "body", dry_run=False, config=no_token_cfg)

    token_cfg = MCPConfig(
        workdir=scoped_config.workdir,
        github_token="fake-token",
        github_repo="varuunnn216/sdlc-agent-orchestrator",
        dry_run=False,
    )
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"number": 42, "html_url": "https://github.com/example/pull/42"}
    with (
        patch("mcp_server.tools.subprocess.run") as mock_sub,
        patch("mcp_server.tools.httpx.post", return_value=mock_resp) as mock_post,
    ):
        mock_sub.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        created = open_pr("fix/bug-1", "Fix BUG-1", "body", dry_run=False, config=token_cfg)
        assert created["dry_run"] is False
        assert created["pr_number"] == 42
        mock_post.assert_called_once()
        assert mock_post.call_args.kwargs["json"]["base"] == "main"

    develop_cfg = MCPConfig(
        workdir=scoped_config.workdir,
        github_token="fake-token",
        github_base_branch="develop",
        dry_run=False,
    )
    with (
        patch("mcp_server.tools.subprocess.run") as mock_sub,
        patch("mcp_server.tools.httpx.post", return_value=mock_resp) as mock_post,
    ):
        mock_sub.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        open_pr("fix/bug-1", "Fix BUG-1", "body", dry_run=False, config=develop_cfg)
        assert mock_post.call_args.kwargs["json"]["base"] == "develop"


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", " yes ", "on"])
def test_dry_run_env_accepts_common_truthy_values(raw: str, monkeypatch) -> None:
    monkeypatch.setenv("DRY_RUN", raw)
    assert MCPConfig().dry_run is True


@pytest.mark.parametrize("raw", ["", "0", "false", "no"])
def test_dry_run_env_falsy_values(raw: str, monkeypatch) -> None:
    monkeypatch.setenv("DRY_RUN", raw)
    assert MCPConfig().dry_run is False


def test_github_env_blank_values_fall_back_and_whitespace_is_stripped(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_REPO", "   ")
    monkeypatch.setenv("GITHUB_BASE_BRANCH", "")
    monkeypatch.setenv("GITHUB_TOKEN", " ghp_example\n")
    cfg = MCPConfig()
    assert cfg.github_repo == "varuunnn216/sdlc-agent-orchestrator"
    assert cfg.github_base_branch == "main"
    assert cfg.github_token == "ghp_example"

    monkeypatch.setenv("GITHUB_REPO", " me/fork ")
    monkeypatch.setenv("GITHUB_BASE_BRANCH", " develop\n")
    cfg = MCPConfig()
    assert cfg.github_repo == "me/fork"
    assert cfg.github_base_branch == "develop"


def test_mcp_server_open_pr_defers_to_dry_run_env(monkeypatch) -> None:
    from mcp_server import server

    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    result = server.open_pr(branch="fix/x", title="Fix x", body="")
    assert result["dry_run"] is True
    assert result["status"] == "simulated"


def test_search_code_is_scoped_and_literal(scoped_config: MCPConfig, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("export default secret", encoding="utf-8")
    os.symlink(tmp_path / "secret.txt", scoped_config.workdir / "link.txt")
    modules = scoped_config.workdir / "node_modules"
    modules.mkdir()
    (modules / "x.js").write_text("export default 1", encoding="utf-8")

    assert search_code("EXPORT default", config=scoped_config) == [
        {"path": "src/App.tsx", "line": 1, "text": "export default function App() {}"}
    ]
    assert search_code("App.*", config=scoped_config) == []
    with pytest.raises(ValueError, match="non-empty"):
        search_code("  ", config=scoped_config)


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "-f", "--orphan", "fix bug", "fix/..", "a..b", "a~1", "a^b", "x:y", "a?b",
     "a*b", "a[b", "a\\b", "fix/", "/fix", "fix.", "fix.lock", "fix/.hidden", "a//b", "a@{1}", "@"],
)
def test_validate_branch_name_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError, match="Invalid branch name"):
        validate_branch_name(bad)


def test_validate_branch_name_strips_and_accepts_valid() -> None:
    assert validate_branch_name("  agent/bug-1-a1b2c3 ") == "agent/bug-1-a1b2c3"
    assert validate_branch_name("fix/BUG-2_v2") == "fix/BUG-2_v2"


def test_open_pr_rejects_option_like_branch_before_running_git(scoped_config: MCPConfig) -> None:
    token_cfg = MCPConfig(workdir=scoped_config.workdir, github_token="fake-token", dry_run=False)
    with patch("mcp_server.tools.subprocess.run") as mock_sub:
        with pytest.raises(ValueError, match="must not start with '-'"):
            open_pr("--orphan", "Fix", "body", dry_run=False, config=token_cfg)
        mock_sub.assert_not_called()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"github_repo": "sdlc-agent-orchestrator"}, "GITHUB_REPO must be 'owner/name'"),
        ({"github_repo": "a/b/c"}, "GITHUB_REPO must be 'owner/name'"),
        ({"github_repo": "https://github.com/a/b"}, "GITHUB_REPO must be 'owner/name'"),
        ({"github_base_branch": "ma in"}, "GITHUB_BASE_BRANCH is invalid"),
        ({"github_base_branch": "fix/bug-1"}, "same as the base branch"),
    ],
)
def test_open_pr_rejects_bad_target_before_running_git(
    scoped_config: MCPConfig, overrides: dict, message: str
) -> None:
    cfg = MCPConfig(workdir=scoped_config.workdir, github_token="fake-token", dry_run=False, **overrides)
    with (
        patch("mcp_server.tools.subprocess.run") as mock_sub,
        patch("mcp_server.tools.httpx.post") as mock_post,
    ):
        with pytest.raises(ValueError, match=message):
            open_pr("fix/bug-1", "Fix BUG-1", "body", dry_run=False, config=cfg)
    mock_sub.assert_not_called()
    mock_post.assert_not_called()


def test_open_pr_dry_run_reports_stripped_branch(scoped_config: MCPConfig) -> None:
    result = open_pr(" fix/bug-1 ", "Fix BUG-1", "", dry_run=True, config=scoped_config)
    assert result["branch"] == "fix/bug-1"


def test_open_pr_strips_title_and_rejects_blank_or_multiline(scoped_config: MCPConfig) -> None:
    dry = open_pr(
        branch="fix/bug-1",
        title="  Fix BUG-1 \n",
        body="",
        dry_run=True,
        config=scoped_config,
    )
    assert dry["title"] == "Fix BUG-1"

    with pytest.raises(ValueError, match="PR title must be non-empty"):
        open_pr("fix/bug-1", "   ", "", dry_run=True, config=scoped_config)
    with pytest.raises(ValueError, match="single line"):
        open_pr("fix/bug-1", "Fix BUG-1\nand more", "", dry_run=True, config=scoped_config)


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (
            422,
            {
                "message": "Validation Failed",
                "errors": [{"message": "A pull request already exists for me:fix/bug-1."}],
            },
            r"\(422\): Validation Failed \(A pull request already exists for me:fix/bug-1\.\)",
        ),
        (404, {"message": "Not Found"}, r"\(404\): Not Found\."),
        (502, None, r"\(502\): Bad gateway"),
    ],
)
def test_open_pr_reports_github_error_message(
    scoped_config: MCPConfig, status: int, payload, expected: str
) -> None:
    import httpx

    request = httpx.Request("POST", "https://api.github.com/repos/me/fork/pulls")
    if payload is None:
        response = httpx.Response(status, text="Bad gateway", request=request)
    else:
        response = httpx.Response(status, json=payload, request=request)
    cfg = MCPConfig(
        workdir=scoped_config.workdir, github_token="fake", github_repo="me/fork", dry_run=False
    )
    with (
        patch("mcp_server.tools.subprocess.run") as mock_sub,
        patch("mcp_server.tools.httpx.post", return_value=response),
    ):
        mock_sub.return_value = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with pytest.raises(ValueError, match=expected) as excinfo:
            open_pr("fix/bug-1", "Fix BUG-1", "body", dry_run=False, config=cfg)
    assert "Branch 'fix/bug-1' was committed" in str(excinfo.value)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('[{"id": "BUG-1",}]', r"bugs\.json is not valid JSON \(line 1, column "),
        ('{"id": "BUG-1"}', r"bugs\.json must be a JSON list of work item objects"),
        ('["BUG-1"]', r"bugs\.json must be a JSON list of work item objects"),
    ],
)
def test_malformed_backlog_file_reports_path(tmp_path: Path, content: str, expected: str) -> None:
    (tmp_path / "backlog").mkdir()
    (tmp_path / "backlog" / "bugs.json").write_text(content, encoding="utf-8")
    cfg = MCPConfig(repo_root=tmp_path)
    with pytest.raises(ValueError, match=expected):
        list_work_items(config=cfg)
    with pytest.raises(ValueError, match=expected):
        get_work_item("BUG-1", config=cfg)


@pytest.mark.parametrize(
    "rel",
    [
        "src/test/cart.test.ts",
        "src/tests/helpers.ts",
        "src/__tests__/App.tsx",
        "src/utils/cart.spec.ts",
        "src/utils/cart.test.ts",
    ],
)
def test_protect_tests_covers_common_test_locations(tmp_path: Path, rel: str) -> None:
    workdir = tmp_path / "workdir"
    target = workdir / rel
    target.parent.mkdir(parents=True)
    target.write_text("// existing test\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t",
                                                 "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=workdir, check=True)
    cfg = MCPConfig(workdir=workdir, dry_run=True, protect_tests=True)

    with pytest.raises(ValueError, match="read-only"):
        write_file(rel, "// faked pass\n", config=cfg)
    # New test files and non-test sources stay writable.
    write_file("src/tests/new.test.ts", "// new\n", config=cfg)
    write_file("src/utils/testing.ts", "export {}\n", config=cfg)
