# Day plan and check-in model

`DayPlan.tla` models one day with one block, two clients that submit and restore plans, and the owner checking in on the block or closing its task. TLC checks that no two plans build on the same version, that a started block never changes, that versions are only added, that nothing is recorded for a block that hasn't started, and that only a new plan or a corrected check-in settles a missed block or an overrun, and then only a plan by a client that had seen it. All rules hold (374 states).

```mermaid
stateDiagram-v2
  s0: Planned
  s1: Not in the plan
  s2: Started, no answer yet
  s3: Answered, and the plan holds
  s4: Out of date
  [*] --> s0
  s0 --> s1: a new or restored plan is accepted [made from the current version] or you close its task
  s0 --> s2: its start arrives
  s2 --> s3: you say it went fine
  s2 --> s4: you say it was missed or overran
  s1 --> s0: a new or restored plan is accepted [made from the current version]
  s3 --> s4: you say it was missed or overran
  s4 --> s3: you say it went fine or a new or restored plan is accepted [made from the current version]
```

Regenerate with the project's `statechart` skill:

```sh
.claude/skills/statechart/scripts/statechart docs/models/day-plan/DayPlan.tla \
  --config docs/models/day-plan/DayPlan.cfg \
  --view docs/models/day-plan/view.mjs --out /tmp/day-plan-chart
```

The model leaves out the checks on block times, changed settings, clashing commitments, and the later block that an overrun reaches. The chart hides clients reading the plan.
