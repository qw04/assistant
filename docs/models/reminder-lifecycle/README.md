# Reminder lifecycle model

`Reminder.tla` models one reminder, two schedulers claiming due reminders through a row lock, and the owner completing, cancelling and snoozing. TLC checks that a reminder fires at most once per due time, never before it is due, that only one scheduler holds a claim at a time, and that completed and cancelled reminders stay that way. All rules hold (33 states).

```mermaid
stateDiagram-v2
  s0: Scheduled
  s1: Cancelled
  s2: Completed
  s3: Due, waiting to fire
  s4: Claimed by a scheduler
  s5: Fired (reminder.due sent)
  [*] --> s0
  s0 --> s1: you cancel it
  s0 --> s2: you complete it
  s0 --> s3: its due time arrives
  s3 --> s0: you snooze it
  s3 --> s4: a scheduler claims it [row unlocked]
  s3 --> s1: you cancel it
  s3 --> s2: you complete it
  s4 --> s5: the scheduler fires it
  s5 --> s1: you cancel it
  s5 --> s2: you complete it
  s5 --> s0: you snooze it
```

Regenerate with the project's `statechart` skill:

```sh
.claude/skills/statechart/scripts/statechart docs/models/reminder-lifecycle/Reminder.tla \
  --config docs/models/reminder-lifecycle/Reminder.cfg \
  --view docs/models/reminder-lifecycle/view.mjs --out /tmp/reminder-chart
```

The model leaves out the clock's exact value (only "due or not") and delivery, which belongs to the notifier.
