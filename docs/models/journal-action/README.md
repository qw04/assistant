# Journal action model

`Action.tla` models one **Action** found in an entry, two devices that can confirm or undo it at once and crash or retry at any step, a reading that adds it without asking or replaces it, and the owner dismissing it, deleting its entry and editing what was made. The answer and the task or reminder are in different schemas, so they are saved one after the other (ADR 0002). TLC checks that no second task or reminder is ever made, that a confirmed action has exactly the one that was confirmed, that a dismissed, undone or replaced one has none left, that an answer never changes except by undoing it, and that whatever a crash cut short can always be done again. All rules hold (470 states).

```mermaid
stateDiagram-v2
  s0: Waiting for your answer
  s1: Confirmed, nothing made yet
  s2: Waiting, but its entry is deleted
  s3: Dismissed
  s4: Replaced
  s5: Confirmed and made, not yet noted
  s6: Confirmed
  s7: Undone, nothing taken back yet
  s8: Undone and taken back, not yet noted
  [*] --> s0
  s0 --> s1: you confirm it, or a reading adds it without asking
  s0 --> s2: you delete the entry
  s0 --> s3: you dismiss it
  s0 --> s4: a newer reading no longer has it
  s1 --> s5: the task or reminder is made
  s2 --> s3: you dismiss it
  s5 --> s6: the action is marked as confirmed
  s6 --> s7: you undo it
  s7 --> s8: the task is deleted or the reminder cancelled
  s8 --> s3: the action is marked as dismissed
```

Regenerate with the project's `statechart` skill:

```sh
.claude/skills/statechart/scripts/statechart docs/models/journal-action/Action.tla \
  --config docs/models/journal-action/Action.cfg \
  --view docs/models/journal-action/view.mjs --out /tmp/action-chart
```

The model leaves out adding an action, and what happens to the task or reminder later. A step that a crash cuts short stays in its orange state until it is repeated. The chart hides crashes and the owner editing what was made.
