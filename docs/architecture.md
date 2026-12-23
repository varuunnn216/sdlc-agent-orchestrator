# Architecture

| Layer | Files | Responsibility |
| --- | --- | --- |
| Workflow | `agent/workflow.py` | Nodes, edges, prompts, budgets |
| Entry points | `agent/orchestrator.py` | Run, resume, approve, reject; checkpoints |
| MCP client | `agent/mcp_client.py` | Starts the server, discovers and calls tools |
| MCP server | `mcp_server/` | Scoped file, search, test, git and PR tools |
| LLM layer | `agent/llm.py` | Provider retry, cooldown and failover |
| API and UI | `api/`, `ui/` | SSE stream and the approval screen |

## Who can do what

| Node | LLM | MCP tools it can reach |
| --- | --- | --- |
| Planner | yes | `read_file`, `search_code` |
| Coder | yes | `read_file`, `search_code`, `write_file` |
| Tester | no | `run_tests`, `get_diff` (called by code) |
| Reviewer | yes | none; it is given the ticket and the diff |
| Publish | no | `open_pr` (called by code, after approval) |

## Decisions

**The tester is not an agent.** Whether tests pass is a fact, so code runs them and reads the exit code. A run with passing tests but no diff counts as a failure.

**Agents share state, not chat history.** Each role starts with a fresh prompt built from the state. The reviewer never sees the coder's reasoning, so it judges the change itself. On a retry the coder gets the failure output and its own diff.

**The reviewer cannot approve by accident.** Its reply must parse as JSON with a known verdict. Anything else is recorded as `unclear` and shown to the person. The reviewer never opens a PR.

**Two kinds of retry.** `llm_call()` retries transport problems such as 429 and 5xx. The graph retries wrong work, with separate limits for tests (2) and review (1).

**Checkpoints happen between nodes.** If the process dies inside the coder, `--resume` reruns the coder from its start. Edits already written stay on disk and the coder reads files before replacing them, so repeating it is safe.

**A failed publish keeps the approval.** The checkpoint stays at `publish`, so approving again retries only that step.

## Trust boundaries

- The process that starts the MCP server sets its working copy, test protection and dry-run mode by environment. A model can only send tool arguments, and `dry_run=false` does not override the server.
- LLM keys never reach the server. GitHub credentials are passed only to the session started after approval.
- Tests run with a minimal environment that has neither. They still execute model-written code on the host, so a public deployment should run in a container.
- Existing tests, `package.json`, and Vite, Vitest and TypeScript config are read-only to agents.
