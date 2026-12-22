# The planner uses fixed rules, not an AI model

Status: superseded by ADR 0007 on 2026-12-22.

The planner places tasks with fixed rules: remove commitments and pinned blocks from the planning hours, order the tasks by the owner's chosen rule, and give each the earliest time that fits. The same inputs always give the same day plan, so it can be tested, explained and undone, and it costs nothing to replan after every change. How long a task takes is learned from check-ins with simple statistics, not a model.

## Considered Options

- **Ask a language model for the whole plan**: handles vague wishes, but can overlap blocks or move a commitment, gives a different plan each time, and adds cost and delay to every replan. A model can still turn words into tasks and settings for the planner to use.
- **A constraint solver**: finds better plans for very full days, but is harder to explain and more than one person's day needs. It could replace the placing step later without changing anything else.
