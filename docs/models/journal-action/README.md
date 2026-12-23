# Journal action model

`Action.tla` models one **Action** found in an entry, two devices that can confirm it at once and crash or retry at any step, and the owner dismissing it, deleting its entry and editing what was made. The answer and the task or reminder are in different schemas, so they are saved one after the other (ADR 0002). TLC checks that no second task or reminder is ever made, that a confirmed action has exactly the one that was confirmed, that a dismissed one has none, that an answer never changes, and that an action cut short by a crash can always be confirmed again. All rules hold (132 states).

```mermaid
stateDiagram-v2
  s0: Waiting for your answer
  s1: Confirmed, nothing made yet
  s2: Waiting, but its entry is deleted
  s3: Dismissed
  s4: Confirmed and made, not yet noted
  s5: Confirmed
  [*] --> s0
  s0 --> s1: you confirm it, with or without changes
  s0 --> s2: you delete the entry
  s0 --> s3: you dismiss it
  s1 --> s4: the task or reminder is made
  s2 --> s3: you dismiss it
  s4 --> s5: the action is marked as confirmed
```

Regenerate with the project's `statechart` skill:

```sh
.claude/skills/statechart/scripts/statechart docs/models/journal-action/Action.tla \
  --config docs/models/journal-action/Action.cfg \
  --view docs/models/journal-action/view.mjs --out /tmp/action-chart
```

The model leaves out adding an action, and what happens to the task or reminder later. The chart hides crashes and the owner editing what was made.
