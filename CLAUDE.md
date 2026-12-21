# Assistant

Agentic capture assistant: capture a photo, screenshot or link, turn it into a reminder or insight card, and resurface it in context. Design and roadmap: the DevOps guide, Parts 14–15 (https://claude.ai/artifact/1eGtVosCZWr9htiQ56oqkF).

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
