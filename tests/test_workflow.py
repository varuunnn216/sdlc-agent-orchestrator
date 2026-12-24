"""Workflow tests: a scripted LLM drives the real graph, MCP server subprocess and checkpointer."""

from __future__ import annotations

import copy
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from apply_case import apply_case

from agent.llm import LLMError, LLMResponse, NormalizedToolCall
from agent.mcp_client import MCPToolClient, MCPToolError
from agent.orchestrator import (
    AgentConfig,
    approve_run,
    load_run,
    reject_run,
    resume_run,
    run_agent,
)
from agent.workflow import parse_review

CART = "src/utils/cart.ts"
APPROVE = '{"verdict": "approve", "comments": []}'
CHANGES = '{"verdict": "request_changes", "comments": ["Handle zero quantity"]}'


def say(text: str) -> LLMResponse:
    return LLMResponse(provider="fake", model="fake", text=text, tokens_in=10, tokens_out=5)


def use(name: str, **args: Any) -> LLMResponse:
    resp = say("")
    resp.tool_calls = [NormalizedToolCall(id="t1", name=name, args=args)]
    return resp


def write(content: str) -> LLMResponse:
    return use("write_file", path=CART, content=content)


GOOD = [write("export const x = 2;\n"), say("Done")]
BAD = [write("export const x = 3;\n"), say("Done")]


class ScriptedLLM:
    """Plays back responses and records what each agent was shown."""

    def __init__(self, *responses: LLMResponse | BaseException) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> LLMResponse:
        self.calls.append({**kwargs, "messages": copy.deepcopy(kwargs["messages"])})
        resp = self.responses.pop(0)
        if isinstance(resp, BaseException):
            raise resp
        return resp

    def prompt(self, index: int) -> str:
        return self.calls[index]["messages"][0]["content"]


@pytest.fixture()
def make_cfg(tmp_path: Path) -> Callable[..., AgentConfig]:
    """A tiny git repo whose `npm test` passes only when cart.ts contains `x = 2`."""
    workdir = tmp_path / "workdir"
    (workdir / "src" / "utils").mkdir(parents=True)
    (workdir / "src" / "test").mkdir()
    (workdir / CART).write_text("export const x = 1;\n", encoding="utf-8")
    (workdir / "src/test/cart.test.ts").write_text("// seeded\n", encoding="utf-8")
    script = f"grep -q 'x = 2' {CART} || (echo expected x to be 2 && exit 1)"
    (workdir / "package.json").write_text(json.dumps({"scripts": {"test": script}}), "utf-8")
    for args in (
        ["init", "-q"],
        ["config", "user.name", "test"],
        ["config", "user.email", "test@example.com"],
        ["add", "-A"],
        ["commit", "-q", "-m", "seed"],
    ):
        subprocess.run(["git", *args], cwd=workdir, check=True)

    def build(**overrides: Any) -> AgentConfig:
        return AgentConfig(
            workdir=workdir,
            log_dir=tmp_path / "logs",
            checkpoint_db=tmp_path / "checkpoints.sqlite",
            dry_run=True,
            **overrides,
        )

    return build


def nodes(events: list[dict[str, Any]]) -> list[str]:
    return [e["node"] for e in events if e["type"] == "node"]


def test_happy_path_pauses_then_approval_publishes(make_cfg) -> None:
    cfg = make_cfg()
    events: list[dict[str, Any]] = []
    llm = ScriptedLLM(use("search_code", query="x ="), say("- Set x to 2"), *GOOD, say(APPROVE))

    state = run_agent("BUG-1", config=cfg, llm=llm, on_event=events.append)

    assert state.status == "awaiting_approval"
    assert nodes(events) == ["planner", "coder", "tester", "reviewer"]
    assert "+export const x = 2;" in state.diff
    assert state.review == {"verdict": "approve", "comments": []}
    assert state.pr_result is None
    assert events[-1]["type"] == "done"
    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=cfg.workdir, capture_output=True, text=True, check=True
    )
    assert len(log.stdout.splitlines()) == 1  # nothing committed before approval

    # Each role is offered only its own tools.
    offered = [{t["name"] for t in c["tools"] or []} for c in llm.calls]
    assert offered[0] == {"read_file", "search_code"}
    assert offered[2] == {"read_file", "search_code", "write_file"}
    assert offered[4] == set()

    approved = approve_run(state, cfg)
    assert approved.status == "approved"
    assert approved.pr_result["dry_run"] is True
    with pytest.raises(ValueError, match="approved"):
        approve_run(approved, cfg)

    # Approval appends to the step log instead of replacing it.
    steps = json.loads((cfg.log_dir / f"{state.run_id}.json").read_text("utf-8"))["steps"]
    assert [s["tool"] for s in steps] == [
        "search_code", "plan", "write_file", "run_tests", "review", "open_pr",
    ]  # fmt: skip


def test_test_failure_goes_back_to_coder_with_output(make_cfg) -> None:
    events: list[dict[str, Any]] = []
    llm = ScriptedLLM(say("Plan"), *BAD, *GOOD, say(APPROVE))
    state = run_agent("BUG-1", config=make_cfg(), llm=llm, on_event=events.append)

    assert state.status == "awaiting_approval"
    assert state.test_failures == 1
    assert nodes(events) == ["planner", "coder", "tester", "coder", "tester", "reviewer"]
    assert "expected x to be 2" in llm.prompt(3)
    assert "+export const x = 3;" in llm.prompt(3)  # the coder sees its earlier attempt


def test_run_fails_when_test_retries_run_out(make_cfg) -> None:
    llm = ScriptedLLM(say("Plan"), *BAD, *BAD, *BAD)
    state = run_agent("BUG-1", config=make_cfg(max_test_retries=2), llm=llm)
    assert state.status == "failed"
    assert state.test_failures == 3
    assert state.error == "Tests failed after 2 retries."


def test_passing_tests_without_a_change_is_not_success(make_cfg) -> None:
    cfg = make_cfg(max_test_retries=0)
    (cfg.workdir / CART).write_text("export const x = 2;\n", encoding="utf-8")
    subprocess.run(["git", "commit", "-qam", "already passing"], cwd=cfg.workdir, check=True)
    state = run_agent("BUG-1", config=cfg, llm=ScriptedLLM(say("Plan"), say("Nothing to do")))
    assert state.status == "failed"
    assert state.tests_passed is False


def test_reviewer_feedback_goes_back_to_coder_once_then_to_a_person(make_cfg) -> None:
    second = [write("export const x = 2; // v2\n"), say("Done")]
    llm = ScriptedLLM(say("Plan"), *GOOD, say(CHANGES), *second, say(CHANGES))
    state = run_agent("BUG-1", config=make_cfg(max_review_retries=1), llm=llm)
    assert "Handle zero quantity" in llm.prompt(4)
    assert state.status == "awaiting_approval"  # escalated, with the objection visible
    assert state.review["verdict"] == "request_changes"
    assert state.review_rejections == 2


@pytest.mark.parametrize("text", ["LGTM!", "{not json}", '{"verdict": "maybe"}', ""])
def test_unreadable_review_is_never_an_approval(text: str) -> None:
    assert parse_review(text)["verdict"] == "unclear"


def test_parse_review_accepts_fenced_json() -> None:
    assert parse_review(f"```json\n{CHANGES}\n```")["verdict"] == "request_changes"


def test_reject_records_reason_and_opens_nothing(make_cfg) -> None:
    cfg = make_cfg()
    state = run_agent("BUG-1", config=cfg, llm=ScriptedLLM(say("Plan"), *GOOD, say(APPROVE)))
    rejected = reject_run(state, "Missing edge case", cfg)
    assert rejected.status == "rejected"
    assert rejected.reject_reason == "Missing edge case"
    assert rejected.pr_result is None


def test_paused_run_can_be_approved_from_its_checkpoint(make_cfg) -> None:
    cfg = make_cfg()
    run_id = run_agent(
        "BUG-1", config=cfg, llm=ScriptedLLM(say("Plan"), *GOOD, say(APPROVE))
    ).run_id

    state, loaded_cfg = load_run(run_id, cfg.checkpoint_db)  # as a new process would
    loaded_cfg.log_dir = cfg.log_dir
    assert state.status == "awaiting_approval"
    assert loaded_cfg.dry_run is True
    assert approve_run(state, loaded_cfg).status == "approved"
    assert load_run("nope", cfg.checkpoint_db) is None


def test_crashed_run_resumes_at_the_unfinished_node(make_cfg) -> None:
    cfg = make_cfg(run_id="bug-1-crash")
    with pytest.raises(KeyboardInterrupt):
        run_agent("BUG-1", config=cfg, llm=ScriptedLLM(say("Plan"), KeyboardInterrupt()))
    assert load_run("bug-1-crash", cfg.checkpoint_db)[0].status == "interrupted"

    events: list[dict[str, Any]] = []
    llm = ScriptedLLM(*GOOD, say(APPROVE))
    state = resume_run("bug-1-crash", cfg, llm=llm, on_event=events.append)
    assert state.status == "awaiting_approval"
    assert nodes(events) == ["coder", "tester", "reviewer"]  # the plan was not redone
    assert state.plan == "Plan"


def test_failed_publish_can_be_retried(make_cfg, monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    cfg = make_cfg()
    state = run_agent("BUG-1", config=cfg, llm=ScriptedLLM(say("Plan"), *GOOD, say(APPROVE)))
    cfg.dry_run = False
    with pytest.raises(MCPToolError, match="GITHUB_TOKEN"):
        approve_run(state, cfg)
    cfg.dry_run = True
    assert approve_run(state, cfg).status == "approved"


def test_tool_errors_are_reported_to_the_model(make_cfg) -> None:
    llm = ScriptedLLM(
        say("Plan"),
        use("write_file", path=CART),  # missing content
        use("run_tests"),  # not this role's tool
        use("write_file", path="src/test/cart.test.ts", content=""),
        use("write_file", path="package.json", content="{}"),
        *GOOD,
        say(APPROVE),
    )
    state = run_agent("BUG-1", config=make_cfg(), llm=llm)
    assert state.status == "awaiting_approval"
    results = [m["content"] for m in llm.calls[6]["messages"] if m["role"] == "tool"]
    assert "content" in results[0]["error"]
    assert "not available to this role" in results[1]["error"]
    assert "read-only" in results[2]["error"]
    assert "read-only" in results[3]["error"]


def tool_results(call: dict[str, Any]) -> list[Any]:
    return [m["content"] for m in call["messages"] if m["role"] == "tool"]


def test_coder_keeps_every_file_it_read(make_cfg) -> None:
    """Reads used to be wiped after two newer tool results, which forced repeat reads."""
    cfg = make_cfg()
    paths = [f"src/{name}.ts" for name in "abc"]
    for path in paths:
        (cfg.workdir / path).write_text(f"// {path}\n", encoding="utf-8")
    reads = say("")
    reads.tool_calls = [
        NormalizedToolCall(id=path, name="read_file", args={"path": path}) for path in paths
    ]
    llm = ScriptedLLM(
        say("Plan"), reads, use("search_code", query="x"), use("search_code", query="y"),
        *GOOD, say(APPROVE),
    )  # fmt: skip
    assert run_agent("BUG-1", config=cfg, llm=llm).status == "awaiting_approval"
    expected = [f"// {path}\n" for path in paths]
    assert tool_results(llm.calls[2])[:3] == expected  # visible on the very next turn
    assert tool_results(llm.calls[5])[:3] == expected  # and still there at the end


def test_repeat_and_outdated_reads_are_compacted(make_cfg) -> None:
    llm = ScriptedLLM(
        say("Plan"),
        use("read_file", path=CART),
        use("read_file", path=f"./{CART}"),  # same file, unchanged
        write("export const x = 2;\n"),
        use("read_file", path=CART),  # it wrote this itself
        say("Done"),
        say(APPROVE),
    )
    run_agent("BUG-1", config=make_cfg(), llm=llm)
    before_write, end = tool_results(llm.calls[3]), tool_results(llm.calls[5])
    assert before_write[0] == "export const x = 1;\n"
    assert "unchanged" in before_write[1]
    assert "older copy" in end[0]
    assert "unchanged" in end[3]


REREAD = use("read_file", path=CART)


def logged_tools(cfg: AgentConfig, run_id: str, phase: str) -> list[str]:
    steps = json.loads((cfg.log_dir / f"{run_id}.json").read_text("utf-8"))["steps"]
    return [s["tool"] for s in steps if s["phase"] == phase]


def test_coder_hands_off_after_repeated_unchanged_reads(make_cfg) -> None:
    cfg = make_cfg()
    events: list[dict[str, Any]] = []
    script = ScriptedLLM(say("Plan"), GOOD[0], REREAD, REREAD, REREAD)

    def llm(**kwargs: Any) -> LLMResponse:
        return script(**kwargs) if kwargs["tools"] else say(APPROVE)  # the reviewer has no tools

    state = run_agent("BUG-1", config=cfg, llm=llm, on_event=events.append)

    assert state.status == "awaiting_approval"
    assert len(script.responses) == 1  # the third re-read was never requested
    assert state.tool_calls == 4  # write + 2 reads + the tester's run
    steps = json.loads((cfg.log_dir / f"{state.run_id}.json").read_text("utf-8"))["steps"]
    handoff = next(s for s in steps if s["tool"] == "handoff")
    reason = "repeated unchanged reads after edit"
    assert (handoff["phase"], handoff["args"]) == ("implement", {})
    assert handoff["result"] == {"reason": reason}
    assert [(e["phase"], e["reason"]) for e in events if e["type"] == "handoff"] == [
        ("implement", reason)
    ]


def test_reads_before_an_edit_do_not_count_towards_handoff(make_cfg) -> None:
    cfg = make_cfg()
    llm = ScriptedLLM(
        say("Plan"), REREAD, REREAD, REREAD, GOOD[0], REREAD, REREAD, say(APPROVE)
    )  # fmt: skip
    state = run_agent("BUG-1", config=cfg, llm=llm)
    assert state.status == "awaiting_approval"
    assert logged_tools(cfg, state.run_id, "implement") == [
        *["read_file"] * 3, "write_file", "read_file", "read_file", "handoff",
    ]  # fmt: skip


def test_another_edit_restarts_the_handoff_count(make_cfg) -> None:
    cfg = make_cfg()
    llm = ScriptedLLM(
        say("Plan"), BAD[0], REREAD, GOOD[0], REREAD, REREAD, say(APPROVE)
    )  # fmt: skip
    state = run_agent("BUG-1", config=cfg, llm=llm)
    assert state.status == "awaiting_approval"
    # One re-read after each edit is fine; only a second one after the same edit hands off.
    assert logged_tools(cfg, state.run_id, "implement") == [
        "write_file", "read_file", "write_file", "read_file", "read_file", "handoff",
    ]  # fmt: skip


def test_planner_never_hands_off(make_cfg) -> None:
    cfg = make_cfg()
    llm = ScriptedLLM(REREAD, REREAD, REREAD, say("Plan"), *GOOD, say(APPROVE))
    state = run_agent("BUG-1", config=cfg, llm=llm)
    assert state.status == "awaiting_approval"
    assert state.plan == "Plan"
    assert logged_tools(cfg, state.run_id, "plan") == [*["read_file"] * 3, "plan"]


def test_failed_write_does_not_replace_the_known_file(make_cfg) -> None:
    llm = ScriptedLLM(
        say("Plan"),
        use("read_file", path="package.json"),
        use("write_file", path="package.json", content="{}"),  # rejected: read-only
        *GOOD,
        say(APPROVE),
    )
    run_agent("BUG-1", config=make_cfg(), llm=llm)
    results = tool_results(llm.calls[3])
    assert "scripts" in results[0]
    assert "read-only" in results[1]["error"]


def test_budgets_stop_the_run(make_cfg) -> None:
    looping = [say("Plan"), *[use("read_file", path=CART) for _ in range(9)]]
    state = run_agent("BUG-1", config=make_cfg(max_tool_calls=3), llm=ScriptedLLM(*looping))
    assert state.status == "budget_exceeded"
    assert state.tool_calls == 3

    state = run_agent(
        "BUG-1", config=make_cfg(max_tokens_per_run=20), llm=ScriptedLLM(*looping)
    )
    assert state.status == "budget_exceeded"
    assert "Token budget" in state.error


def test_llm_failure_and_cancel_end_the_run(make_cfg) -> None:
    error = LLMError("quota_exhausted", "No quota left.", provider="gemini")
    state = run_agent("BUG-1", config=make_cfg(), llm=ScriptedLLM(error))
    assert state.status == "failed"
    assert state.error_detail["kind"] == "quota_exhausted"

    cfg = make_cfg()
    cfg.cancel_event.set()
    assert run_agent("BUG-1", config=cfg, llm=ScriptedLLM()).status == "cancelled"


def test_server_gets_no_secrets_and_cannot_be_talked_out_of_dry_run(make_cfg, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSecret")
    cfg = make_cfg()
    with MCPToolClient(cfg.workdir) as mcp:
        assert "GITHUB_TOKEN" not in mcp._params.env
        pr = mcp.call("open_pr", {"branch": "b", "title": "t", "body": "", "dry_run": False})
        assert pr["dry_run"] is True
        with pytest.raises(MCPToolError, match="traversal"):
            mcp.call("read_file", {"path": "../../etc/passwd"})


def test_real_publish_does_not_corrupt_the_stdio_protocol(make_cfg) -> None:
    """git prints to stdout, which is the MCP channel; the session must survive open_pr."""
    from mcp_server.tools import MCPConfig, open_pr

    cfg = make_cfg()
    (cfg.workdir / CART).write_text("export const x = 2;\n", encoding="utf-8")
    config = MCPConfig(workdir=cfg.workdir, github_token="fake", dry_run=False)
    with (
        patch("mcp_server.tools.httpx.post") as post,
        patch("mcp_server.tools.subprocess.run", wraps=subprocess.run) as run,
    ):
        post.return_value.json.return_value = {"number": 1, "html_url": "https://x/1"}
        assert open_pr("agent/x", "Fix", "", config=config)["status"] == "created"
    assert run.call_args_list
    assert all(c.kwargs["capture_output"] for c in run.call_args_list)
    assert all(c.kwargs["stdin"] is subprocess.DEVNULL for c in run.call_args_list)


@pytest.mark.skipif(
    not (Path(__file__).parent.parent / "sample-app" / "node_modules").exists(),
    reason="needs `npm ci` in sample-app",
)
def test_bug_1_end_to_end_with_real_vitest(tmp_path: Path) -> None:
    root = Path(__file__).parent.parent
    workdir = tmp_path / "work"
    apply_case("BUG-1", workdir=workdir)
    broken = (workdir / CART).read_text("utf-8")
    fixed = (root / "sample-app" / CART).read_text("utf-8")
    assert broken != fixed
    cfg = AgentConfig(
        workdir=workdir, log_dir=tmp_path / "logs", checkpoint_db=tmp_path / "c.sqlite", dry_run=True
    )
    wrong = broken + "\n// attempted fix\n"
    llm = ScriptedLLM(
        say("Plan"), write(wrong), say("Done"), write(fixed), say("Done"), say(APPROVE)
    )
    state = run_agent("BUG-1", config=cfg, llm=llm)
    assert state.status == "awaiting_approval"
    assert state.test_failures == 1
    assert "cart.test.ts" in llm.prompt(3)
