# Where the skills in .claude/skills come from

All three sources are MIT licensed; their licence files are in this folder.
Copied on 2026-12-21. Folder names are unchanged, because some skills call others by name.

| Source | Commit | Skills |
|---|---|---|
| github.com/mattpocock/skills | 6634aff3416b | setup-matt-pocock-skills, grilling, domain-modeling, to-spec, to-tickets, writing-for-agents, implement, tdd, diagnosing-bugs, code-review, pr, git-guardrails-claude-code, wizard, implement-spec, triage, retro |
| github.com/addyosmani/agent-skills | 6d9652ef3c1d | constraint-driven-development, api-and-interface-design, source-driven-development, code-simplification, security-and-hardening, performance-optimization, ci-cd-and-automation, observability-and-instrumentation, git-workflow-and-versioning, shipping-and-launch |
| github.com/cursor/plugins (pstack) | 6e5454d31229 | principle-type-system-discipline, principle-make-operations-idempotent, principle-separate-before-serializing-shared-state, create-verification-skill, maintain-verification-skill, blast-radius, statechart, principle-explain-the-number, benchmark-checklist, arena |

Changes from upstream: statechart/scripts/test (the skill's own test suite) was left out.
