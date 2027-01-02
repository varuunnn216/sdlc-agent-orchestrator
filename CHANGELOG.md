# Changelog

All notable documentation and repository updates to `sdlc-agent-orchestrator` are documented in this file.

## Unreleased
- `.env.example` now lists the optional tuning and deployment settings the code reads (`MAX_TOKENS_PER_RUN`, `LLM_SHORT_RETRY_MAX_S`, `CONTEXT_COMPACTION`, `APP_ENV`, `ALLOWED_ORIGINS`, `TRUST_PROXY`, `TRUSTED_IP_HEADER`) with their defaults.
- Resuming, approving or rejecting a run now reports a malformed `logs/<run_id>.json` with its path and the JSON error or missing fields, and ignores unknown step keys, instead of a bare `JSONDecodeError`, `KeyError` or `TypeError`.
- With `SDLC_PROTECT_TESTS` on, existing tests under `tests/` or `__tests__/` directories and `*.spec.*` files are now read-only too, not just `test/` folders and `*.test.*` files, so an agent can no longer fake a pass by editing them.
- A malformed `backlog/bugs.json` or `stories.json` now fails with the file's path and the line and column of the JSON error, and a file that isn't a list of objects is rejected, instead of a bare `JSONDecodeError` or an `AttributeError` from a dict's keys being treated as work items.
- MCP `read_file` on a directory (e.g. `src`) now says it is a directory and points to `list_files`, instead of a misleading `File not found`.
- `open_pr` now reports GitHub's own error when creating the PR fails (e.g. `422: Validation Failed (A pull request already exists ...)`) and says the branch was already committed/pushed, instead of a bare `HTTPStatusError` with no reason.
- `scripts/reset.py` now refuses a `--workdir` that is a regular file or a symbolic link with a clear usage error, instead of crashing in `rmtree` with `NotADirectoryError` or "Cannot call rmtree on a symbolic link".
- With `--resume`/`--budget`, `evals/run.py` now ignores unknown keys in `progress.json` and reports a malformed file (bad JSON, wrong shape, missing fields) with its path and how to recover, instead of a `JSONDecodeError`/`TypeError` traceback.
- `evals/run.py --case` now accepts any casing or surrounding spaces (`bug-6` runs as `BUG-6`, so its result and `--resume` key match) and rejects an unknown ID with a usage error before pacing or starting an agent run.
- `LLM_PROVIDER_ORDER` now drops duplicate providers and logs a warning naming unknown ones (e.g. `gemeni`), falling back to the default order when none are valid, instead of failing with a misleading "No LLM provider API keys are configured".
- A provider's `Retry-After` header in HTTP-date form is now honoured as a delay, and negative, NaN or infinite values are ignored (falling back to the delay in the error body) instead of an `inf` crashing the cooldown with an `OverflowError`.
- `ALLOWED_ORIGINS` entries now have trailing slashes dropped (a browser's `Origin` never has one, so `https://app.example.com/` silently blocked the UI), and a blank value falls back to the local dev origins instead of allowing none.
- `POST /api/runs/{run_id}/reject` now strips the reason and records the default "Rejected by reviewer" for a blank one, instead of storing an empty `reject_reason`.
- With `TRUST_PROXY` on, a blank `TRUSTED_IP_HEADER` now falls back to `X-Forwarded-For` and surrounding whitespace is ignored, instead of looking up a header that never exists and rate-limiting every visitor as the proxy's IP.
- `evals/run.py` now checks `cases.jsonl` up front and reports a malformed line or a case missing `id`/`type`/`difficulty` with its file and line number, instead of a bare `JSONDecodeError` or a `KeyError` after that case's agent run.
- A blank work item ID now fails with `Work item ID must be non-empty` from `get_work_item`, and `POST /api/runs` returns a 422 for a blank `item_id`, instead of a "not found" error listing every known ID.
- `open_pr` now checks that `GITHUB_REPO` is `owner/name` and `GITHUB_BASE_BRANCH` is a valid branch different from the PR branch before running git, so a bad setting no longer leaves a pushed branch behind a failed GitHub API call.
- A blank `GITHUB_REPO` or `GITHUB_BASE_BRANCH` now falls back to the default repo/`main`, and surrounding whitespace (e.g. a trailing newline on `GITHUB_TOKEN`) is stripped, instead of producing a `repos//pulls` URL, an empty PR base or an invalid auth header.
- A malformed, non-positive or non-finite `LLM_SHORT_RETRY_MAX_S` now falls back to the 120s default with a warning, instead of crashing the run with a `ValueError` the first time a provider returns 429.
- `list_work_items` (MCP tool and `GET /api/work-items`) now ignores case and whitespace in its `type`/`status` filters and rejects an unknown type such as `bugs` with an error naming `bug`, `story` and `all` (a 400 from the API) instead of returning an empty list.
- `open_pr` now strips the PR title, reports a blank title as `PR title must be non-empty.` (instead of blaming the branch too), and rejects multi-line titles that git would split into a subject and body.
- `evals/results/progress.json` is now written to a temp file and swapped into place, so interrupting an eval mid-save can no longer leave a truncated file that breaks `--resume`/`--budget`.
- The eval runner's final Vitest check now uses `TEST_TIMEOUT_S` like the agents' `run_tests` tool, instead of a fixed 60s that could fail a case on a slow host after the agent's own tests passed.
- Run logs are now written to a temp file and swapped into place, so a crash mid-write can no longer leave a truncated `logs/<run_id>.json` that breaks `--resume`.
- `POST /api/runs` now normalises `item_id` (e.g. `" bug-1 "` becomes `BUG-1`), so run IDs and working directories no longer contain stray spaces and the reported item ID matches the backlog.
- `CONTEXT_COMPACTION=off` now disables context compaction like `0`/`false`/`no`, instead of silently leaving it on.
- A malformed, zero or negative `MAX_TOKENS_PER_RUN` / `<PROVIDER>_MAX_TOKENS_PER_RUN` is now ignored, falling back to the next setting or the model default, instead of crashing the run's budget check or ending it on the first step.
- `MAX_RUN_SECONDS` and `TEST_TIMEOUT_S` set the run and Vitest time limits, so the demo can finish on a slow free host. The defaults are unchanged.
- UI redesign in the portfolio's family (Unbounded, Onest, Geist Mono, navy and violet), with one colour per role used everywhere that role appears. The hero and the live run show a point cloud that takes the shape of whoever holds the ticket; the landing page draws the workflow with its two return paths and a tool access table. Adds a light mode and removes the Hairline and JetBrains Mono packages.
- Landing page tightened: smaller section heads, one body size for intros, less space between sections, the MCP section in two columns, and a slow dot-grid background that stays still with reduced motion.
- **UI rebuilt on Meta's Astryx design system** (React 19, a dark `sdlc` theme extending Neutral): the landing page now shows the agent graph, each role's tool allowlist, the MCP server's tools and a recorded BUG-1 diff, with a Hairline relay figure in the hero; the run view shows agents, MCP calls (including the coder handoff) and the diff via Astryx `ChatToolCalls` and `CodeDiff`. React Bits components and the animated background are gone, and both run pages share one `useAgentRun` hook.
- The coder now hands off to the tester after two re-reads of unchanged files following an edit, instead of spending the run's tool-call limit on them. The handoff is logged and sent as a `handoff` event.
- LLM calls now give 429 waits and other failures (5xx, timeouts, malformed `tool_use_failed` calls) separate retry budgets, and a run that ends on a non-429 error reports `provider_unavailable` instead of "Today's free AI capacity is used up".
- Security: upgraded the sample app's test tools (Vitest 5, jsdom 29, jest-dom 8), clearing 8 npm advisories, 3 of them critical. They need Node 22.12+, so the Docker image now uses Node 22.
- **Multi-agent workflow:** replaced the single agent loop with a LangGraph workflow of planner, coder, tester and reviewer, with bounded retries and SQLite checkpoints. Runs can be approved after an API restart, and `--resume` continues a crashed run.
- Fixed the coder losing files it had just read: context compaction wiped every `read_file` result older than the last two tool calls, forcing repeat reads. It now keeps one current copy of each file and drops only copies replaced by a newer read or write.
- **Agents now use the MCP server** over stdio instead of importing its functions. Added `list_files`, `search_code` and `get_diff`.
- MCP server: the working copy comes from `SDLC_WORKDIR`, `DRY_RUN` can no longer be overridden by a caller, and existing tests and test config can be made read-only.
- Fixed `open_pr` letting git print to stdout, which is the MCP protocol channel.
- Fixed approval and rejection overwriting a run's step log.
- Cancelling a run now stops the agent instead of leaving it running in the background.
- Removed the unused Gemini-only and Anthropic-only loops and the `anthropic` dependency.
- Default limits are now 25 tool calls and 300 active seconds per run, to cover the extra agents.
- `ALLOW_REAL_PR` and `TRUST_PROXY` now accept `on` like `DRY_RUN` does (`1`/`true`/`yes`/`on`), instead of silently treating `on` as disabled.
- MCP `open_pr` now validates the branch name (git ref rules, no leading `-`) and strips surrounding whitespace before running git, instead of passing option-like or invalid names to `git checkout -B`.
- `scripts/reset.py` now refuses a `--workdir` that is, contains or sits inside `sample-app/`, instead of deleting the sample app source.
- `evals/run.py` now rejects zero, negative or non-numeric `--limit` / `--passes` / `--budget` values (a negative `--limit` used to silently drop cases from the end).
- Eval runner no longer crashes when a `*_RPM` / `*_TPM` env var is set to `inf`; it falls back to the default limit like other invalid values.
- Agent runs no longer crash when the model sends a tool call with a missing or non-string argument; the error is reported back to the model instead.
- MCP `read_file` / `write_file` now give clear errors for non-UTF-8 files and directory targets.
- Malformed `DEMO_MAX_RUNS_PER_IP_PER_DAY` / `DEMO_MAX_GLOBAL_RUNS_PER_DAY` values now fall back to the defaults (5 / 50) with a warning instead of failing every demo request.
- MCP `get_work_item` now matches IDs regardless of case or surrounding whitespace (e.g. `bug-2`) and lists the known IDs when one isn't found.
- MCP server `open_pr` now honours `DRY_RUN` (accepting `1`/`true`/`yes`/`on`) when the caller omits `dry_run`, instead of always opening a real PR.
- Pinned `mcp<2`: 2.x removed `mcp.server.fastmcp`, which broke the MCP server on fresh installs.
- `scripts/apply_case.py` accepts case IDs in any case (e.g. `bug-1`) and lists the known IDs when one isn't found.
- Eval runner now falls back to default rate limits when `*_RPM` / `*_TPM` env vars are malformed, instead of crashing.
- Added `.github/ISSUE_TEMPLATE/bug_report.md` and `.github/CODEOWNERS`.

## 2026-11-19
- Added `.editorconfig`, `.gitattributes`, `CONTRIBUTING.md`, and `.github/PULL_REQUEST_TEMPLATE.md`.

## 2026-11-16
- Standardized `README.md` with architecture diagram, CI badge, and recorded evaluation output.
- Added MIT `LICENSE` and `SECURITY.md`.
