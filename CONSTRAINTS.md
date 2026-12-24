# Constraints

Last reviewed: 2026-12-24 by @qw04

The quality bar for this repository. CI enforces every row; a pull request that fails one does not merge. Two rows work differently: the age of dependencies is enforced by uv and npm when a version is locked, and known weaknesses with a fix are looked for every Monday, which opens an issue.

## Floor (always enforced)

- No new suppression comments: `# type: ignore`, `# noqa`, `# pragma: no cover`; in the web app `eslint-disable`, `@ts-ignore`, `@ts-expect-error`, `@ts-nocheck`, `prettier-ignore`, `v8 ignore`.
- No skipped, xfailed or deleted tests without a reason in the commit message.
- No unimplemented stubs: `raise NotImplementedError`, `pass` as a function body, bare `except: pass`.
- No secrets in source or history.
- This file, the ruff and mypy settings in `pyproject.toml`, `fail_under`, the web app's `eslint.config.js` and `tsconfig.json`, and `LEAST` in `web/tests/support/coverage.ts` are not weakened to make a change pass.

## Enforced with numbers

| Dimension | Rule | Checked by | Runs at |
|-----------|------|-----------|---------|
| Lint | Zero errors | `uv run ruff check .` | every edit, CI |
| Format | No diff | `uv run ruff format --check .` | every edit, CI |
| Types | Zero errors, strict mode | `uv run mypy libs services tests` | every edit, CI |
| Tests | All pass against real Postgres, migrations applied from zero | `uv run pytest` | task end, CI |
| Coverage | Total at least `fail_under` in `pyproject.toml` (99.4%, measured 2026-12-24) | `uv run pytest --cov` | task end, CI |
| Secrets | No findings in the repository or its history | `gitleaks` in `scanners/compose.yaml` | CI |
| Dependencies | No known vulnerabilities | `osv-scanner` in `scanners/compose.yaml` | CI |
| Age of dependencies | A new version waits 7 days, unless let through by name ([docs/updates.md](docs/updates.md)) | `exclude-newer` in `pyproject.toml`, `min-release-age` in `web/.npmrc` | when a version is locked |
| Known weaknesses with a fix | None in the locked packages or the images | `scanners/weekly.sh` | every Monday |
| Images | Every changed service's image builds | `docker build -f services/<name>/Dockerfile .` | CI |
| Web app lint | Zero errors or warnings; no comment can switch a rule off | `npm run lint` in `web/` | every edit, CI |
| Web app format | No diff | `npm run lint` in `web/` | every edit, CI |
| Web app types | Zero errors, strict mode, against types made from the API's own description | `npm run typecheck` in `web/` | every edit, CI |
| Web app tests | All pass in a real browser against the real gateway and Postgres, at iPhone and laptop sizes; CI adds Safari's engine | `npm test` in `web/` | task end, CI |
| Web app coverage | Lines and branches at least `LEAST` in `web/tests/support/coverage.ts` (99% and 96%, measured 2026-12-24) | `npm test` in `web/`; in CI, `npm run coverage` on all parts of the tests together | task end, CI |
| Web app accessibility | No serious or critical axe finding on any page, in light and dark | `expectAccessible` in `npm test` | task end, CI |
| Web app dependencies | No known vulnerabilities in `web/package-lock.json` | `osv-scanner` as above; `npm audit` in `just check` | task end, CI |
| Web app addresses | Nothing loaded from another address | the gateway's Content-Security-Policy, and every browser test | task end, CI |

`just check` runs the first five rows and the web app's locally; `just scan` runs the scanners.

## Ratchets

Coverage only moves up: when a change raises it, raise `fail_under`, or `LEAST` for the web app, in the same pull request.

## Exceptions

| ID | Rule | Path | Reason | Owner | Expires |
|----|------|------|--------|-------|---------|
| G1 | gitleaks `curl-auth-header` | `README.md` in commit 64cd5e3 | The local placeholder token `dev-token` in a curl example; the README now reads it from `$API_TOKEN` | @qw04 | never (history) |
| A1 | Age of dependencies | Versions in `uv.lock` and `web/package-lock.json` from before the rule, such as `starlette` 1.11.2 and `vite` 8.4.6 | Already in use when the rule came | @qw04 | 2026-12-31, when all are a week old |
| W1 | Known weaknesses with a fix | Go's `stdlib` and `golang.org/x/sys` in `scanners/images.toml` | They are in gosu, in the Postgres image. It only changes user at start-up, and only the image's maintainers can rebuild it | @qw04 | 2027-06-30 |
