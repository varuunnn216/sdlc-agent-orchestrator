# SDLC Agent Orchestrator

[![CI](https://github.com/varuunnn216/sdlc-agent-orchestrator/actions/workflows/ci.yml/badge.svg)](https://github.com/varuunnn216/sdlc-agent-orchestrator/actions/workflows/ci.yml)

A multi-agent workflow that takes a backlog ticket to a reviewed diff. A planner, coder, tester and reviewer run as a LangGraph state machine, work on a React + TypeScript storefront only through an MCP server, and pause for human approval before any commit or PR.

**Live Demo:** https://sdlc-ai-flow.vercel.app/

## How it works

```mermaid
flowchart LR
    P["Planner<br/>LLM, read-only"] --> C["Coder<br/>LLM, read + write"]
    C --> T["Tester<br/>Vitest, no LLM"]
    T -->|"fail (max 2 retries)"| C
    T -->|pass| R["Reviewer<br/>LLM, no tools"]
    R -->|"request changes (max 1)"| C
    R --> H{"Human approval<br/>interrupt()"}
    H -->|approve| PR["Publish PR"]
    H -->|reject| X["Stop"]
```

- **State:** one typed, JSON-only state is passed between nodes and checkpointed to SQLite after each one. A paused run can be approved, and a crashed run resumed, from a new process.
- **Retries:** test failures and review comments are graph edges back to the coder with counters. LLM rate limits and failover are handled separately in `agent/llm.py`.
- **Tool calling:** agents start `mcp_server` as a subprocess, discover its tools, and call them over stdio. Each role is offered only the tools it needs.
- **Human approval:** the PR node can only be reached by resuming the interrupt with an approval. If the reviewer still objects after its retry, the objection is shown to the person deciding.
- **Guardrails:** paths are scoped to an isolated copy, existing tests and test config are read-only, and tool, token and time budgets apply to the whole run.

See [docs/architecture.md](docs/architecture.md) for the design decisions.

## Use the MCP server on its own

It is a standard stdio server, so any MCP host can use it. With Claude Code, from the repo root:

```bash
python scripts/apply_case.py BUG-1          # creates .work/sample-app
claude mcp add sdlc \
  -e PYTHONPATH="$PWD" -e SDLC_WORKDIR="$PWD/.work/sample-app" \
  -e SDLC_PROTECT_TESTS=true -e DRY_RUN=true \
  -- "$PWD/.venv/bin/python" -m mcp_server.server
```

Tools: `list_work_items`, `get_work_item`, `list_files`, `search_code`, `read_file`, `write_file`, `get_diff`, `run_tests`, `open_pr`.

## Results

There is no meaningful pass rate yet. The last recorded run ([`evals/results/latest.md`](evals/results/latest.md), 17 Nov 2026) used the earlier single-agent loop and stopped after 2 of 15 cases: one hit the time limit and one hit provider quota. The multi-agent workflow has not been evaluated with a live model. `python evals/run.py` runs all 15 cases with your own keys.

## Tech stack
- **Backend & Agent:** Python 3.12, LangGraph, MCP (server and client), FastAPI, SSE, SQLite, Ruff, Pytest
- **LLM Providers (failover):** Groq (`openai/gpt-oss-120b`), Cerebras (`gpt-oss-120b`), Gemini (`gemini-3.6-flash`)
- **Frontend & Sample App:** React, TypeScript, Vite, Tailwind CSS, Vitest
- **Deployment:** Docker Compose, Render (`render.yaml`), Vercel (`sdlc-ai-flow.vercel.app`)

## Run locally

1. **Install Python & Node dependencies:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cd sample-app && npm install && cd ..
   cd ui && npm install && cd ..
   ```

2. **Configure environment:**
   ```bash
   cp .env.example .env
   ```
   Env vars in `.env.example`: `LLM_PROVIDER_ORDER`, `GROQ_API_KEY`, `GROQ_MODEL`, `CEREBRAS_API_KEY`, `CEREBRAS_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GITHUB_TOKEN`, `GITHUB_REPO`, `GITHUB_BASE_BRANCH`, `ALLOW_REAL_PR`, `DEMO_MAX_RUNS_PER_IP_PER_DAY`, `DEMO_MAX_GLOBAL_RUNS_PER_DAY`.

3. **Start backend & UI:**
   ```bash
   uvicorn api.main:app --reload --port 8000
   # In a second terminal:
   cd ui && npm run dev
   ```
   Open `http://localhost:5173`. Or run both via Docker Compose: `docker compose up --build -d`.

## Tests and evals

```bash
# Python lint & unit tests (MCP scoping, agent loop, evals, API)
.venv/bin/ruff check api agent mcp_server evals tests scripts
.venv/bin/pytest -v

# Sample app Vitest suite
cd sample-app && npm test

# Run one ticket from the terminal, then decide
.venv/bin/python scripts/apply_case.py BUG-1
.venv/bin/python -m agent.orchestrator BUG-1 --dry-run
.venv/bin/python -m agent.orchestrator --approve RUN_ID   # or --reject / --resume

# Run 15-case evaluation suite (isolated working copies; requires LLM API key)
.venv/bin/python evals/run.py
# Or run a held-out smoke case:
.venv/bin/python evals/run.py --case BUG-6
```

## Limitations and what I would do next
- **Local checkpoints:** runs are stored in SQLite and working copies on local disk, so they survive an API restart but not a redeploy on a host without persistent disk. Next: Postgres checkpointer and a job queue.
- **Interrupted runs need the CLI:** the API reports them, but resuming is `--resume RUN_ID`.
- **No user authentication:** Intended for local/demo use with IP rate limits (`DEMO_MAX_RUNS_PER_IP_PER_DAY`). Next: add GitHub OAuth for multi-user workspaces.
- **Symlinked `node_modules`:** `scripts/reset.py` symlinks `sample-app/node_modules` into isolated copies for speed, assuming no new npm packages are installed by the agent.

## License
[MIT](LICENSE) © 2026 Varun Singh · See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).
