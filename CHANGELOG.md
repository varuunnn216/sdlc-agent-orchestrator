# Changelog

All notable documentation and repository updates to `sdlc-agent-orchestrator` are documented in this file.

## Unreleased
- `scripts/apply_case.py` accepts case IDs in any case (e.g. `bug-1`) and lists the known IDs when one isn't found.
- Eval runner now falls back to default rate limits when `*_RPM` / `*_TPM` env vars are malformed, instead of crashing.
- Added `.github/ISSUE_TEMPLATE/bug_report.md` and `.github/CODEOWNERS`.

## 2026-11-19
- Added `.editorconfig`, `.gitattributes`, `CONTRIBUTING.md`, and `.github/PULL_REQUEST_TEMPLATE.md`.

## 2026-11-16
- Standardized `README.md` with architecture diagram, CI badge, and recorded evaluation output.
- Added MIT `LICENSE` and `SECURITY.md`.
