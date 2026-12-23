# Constraints

Last reviewed: 2026-12-21 by @qw04

The quality bar for this repository. CI enforces every row; a pull request that fails one does not merge.

## Floor (always enforced)

- No new suppression comments: `# type: ignore`, `# noqa`, `# pragma: no cover`.
- No skipped, xfailed or deleted tests without a reason in the commit message.
- No unimplemented stubs: `raise NotImplementedError`, `pass` as a function body, bare `except: pass`.
- No secrets in source or history.
- This file, the ruff and mypy settings in `pyproject.toml`, and `fail_under` are not weakened to make a change pass.

## Enforced with numbers

| Dimension | Rule | Checked by | Runs at |
|-----------|------|-----------|---------|
| Lint | Zero errors | `uv run ruff check .` | every edit, CI |
| Format | No diff | `uv run ruff format --check .` | every edit, CI |
| Types | Zero errors, strict mode | `uv run mypy libs services tests` | every edit, CI |
| Tests | All pass against real Postgres, migrations applied from zero | `uv run pytest` | task end, CI |
| Coverage | Total at least `fail_under` in `pyproject.toml` (98.9%, measured 2026-12-23) | `uv run pytest --cov` | task end, CI |
| Secrets | No findings in the repository or its history | `gitleaks git . --redact` | CI |
| Dependencies | No known vulnerabilities | `osv-scanner scan source -r .` | CI |
| Images | Every changed service's image builds | `docker build -f services/<name>/Dockerfile .` | CI |

`just check` runs the first five rows locally; `just scan` runs the scanners.

## Ratchets

Coverage only moves up: when a change raises it, raise `fail_under` in the same pull request.

## Exceptions

| ID | Rule | Path | Reason | Owner | Expires |
|----|------|------|--------|-------|---------|
| G1 | gitleaks `curl-auth-header` | `README.md` in commit 64cd5e3 | The local placeholder token `dev-token` in a curl example; the README now reads it from `$API_TOKEN` | @qw04 | never (history) |
