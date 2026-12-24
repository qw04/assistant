# Assistant

Read CONSTRAINTS.md before writing code. Do not weaken it to make a change pass.

Personal assistant: journal entries become tasks, submitted day plans give them time, and reminders fire. Design and build order: the whole-project plan (https://claude.ai/artifact/WdTDMKUgec8q39HnTC1DP8). DevOps practices: the DevOps guide, Parts 14–15 (https://claude.ai/artifact/1eGtVosCZWr9htiQ56oqkF); where the two differ on order, the plan wins.

The owner approves tickets and merges. Between those, build, test, review and open one pull request per ticket without asking. Work outside an approved ticket, anything that costs money and anything that touches live data needs asking first.

## Skills

This project uses the skills in `.claude/skills` (sources in `.claude/skills-licenses/SOURCES.md`). One skill per job: use these, not Claude Code's built-in skills for the same job. In particular, review with this project's `code-review`, never the built-in `/code-review`; also not `/ship`, `/simplify` or `/security-review`.

| Job | Skill |
|---|---|
| Question a plan | grilling |
| Glossary and ADRs (`docs/adr/`) | domain-modeling |
| Spec, then tickets | to-spec, to-tickets |
| Implement a ticket | implement (calls tdd and code-review) |
| Build a whole spec with parallel implementer subagents | implement-spec |
| Triage incoming issues and external PRs | triage |
| Improve the agent environment after a session | retro |
| Debug | diagnosing-bugs |
| Simplify | code-simplification |
| Review | code-review; blast-radius for impact beyond the diff |
| Security | security-and-hardening |
| API and event contracts | api-and-interface-design |
| Check official docs (Claude API, AWS) | source-driven-development |
| Commits, branches, versions; PR body | git-workflow-and-versioning; pr |
| CI/CD | ci-cd-and-automation |
| Tracing, logs, metrics, alerts | observability-and-instrumentation |
| Quality bar | constraint-driven-development |
| End-to-end checks | create-verification-skill, maintain-verification-skill |
| Trust a number (eval, benchmark) | principle-explain-the-number, benchmark-checklist |
| Performance work | performance-optimization |
| Go-live checklist | shipping-and-launch |
| Steps only the user can do | wizard |
| Reminder lifecycle model | statechart |
| Compare prompt versions | arena |
| Writing CLAUDE.md or skills | writing-for-agents |

Design rules that always apply: principle-type-system-discipline, principle-make-operations-idempotent, principle-separate-before-serializing-shared-state.

## Commands

- `just install` installs everything; `just db` starts Postgres for tests (or run `docker compose up -d --wait test-db`).
- `just check` runs lint, format check, strict mypy and tests with coverage, then the web app's (`just check-web`); `just scan` runs gitleaks and osv-scanner. Together with the image builds, that is everything CI checks. CI splits it over jobs that run side by side; main requires "Lint, types, tests", which passes only if all the jobs it needs do, image builds included.
- Tests use real Postgres from `TEST_DATABASE_URL` (default `localhost:5433/assistant_test`) and apply migrations from zero. The name must end in `_test`, and the user must be a superuser.
- `tests/test_week.py` (planning) and `tests/test_journal_week.py` (the journal) each run a whole week across every service, with `tests/simulated_week.py` as their owner. Put a test in `tests/` only if it needs more than one service.
- `just up` runs the whole stack; the gateway serves the web app at http://localhost:8000/app/ and the API's docs at /docs. The app and the requests sent from /docs need a sign-in (README.md). `just web` serves the app while you change it, to a browser signed in at :8000.
- `web/README.md` says how to run only some of the browser tests.
- The web app needs Node 24. In Claude Code's cloud containers: `export PATH=/opt/node24/bin:$PATH`.
- New versions of packages wait a week, and images and actions are pinned. Read `docs/updates.md` before adding or updating one.

## Layout rules

- Each deployable is a folder in `services/`; shared code is a library in `libs/`. Services never import from each other (docs/adr/0001).
- Each domain library owns one Postgres schema and is the only code that touches it (docs/adr/0002).
- Each service has its own database user, with the rights that `assistant_database.users` lists (docs/adr/0016). A new schema has to be added there.
- `services/scheduler` only fires due reminders; when tasks happen comes from the day plans the planner keeps (docs/adr/0005). Nothing in the backend makes those plans: they are submitted and checked, and no model or agent is chosen yet, so assume none (docs/adr/0007). The same goes for readings of journal entries (docs/adr/0012).
- `web/` is the app; the gateway serves it under `/app` (docs/adr/0015). It holds no rules of its own. A view stays in its folder in `web/src/views/` and uses the shared parts in `web/src/shared/`, listed in `web/README.md`.
- Every reminder state change goes through `assistant_reminders.lifecycle`; the rules are model-checked in `docs/models/reminder-lifecycle/`.
- Every address of the API needs a sign-in and shows only its account's data. `services/gateway/tests/test_every_address.py` fails until a new one is added to it.
- Events live in `libs/events`, carry `type`, `version` and a deterministic `event_id`, and change only by adding a new version.

## Agent skills

### Issue tracker

GitHub Issues on qw04/assistant. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the root. See `docs/agents/domain.md`.
