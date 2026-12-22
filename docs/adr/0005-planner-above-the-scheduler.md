# The planner is a separate layer above the scheduler

The planner keeps the day plans, which say when tasks happen, and the scheduler only fires reminders that are due, so the planner owns tasks, commitments and day plans in its own schema and reaches reminders through `libs/reminders` like any other caller (ADR 0002). Reminders keep working when planning fails, and a replan never touches the code that fires.

## Considered Options

- **Extend the scheduler to plan the day**: one service fewer, but slow or faulty planning could then delay a reminder that is due now.
- **Put due times only in the day plan and drop stored reminders**: no copying, but quick reminders have no block, and firing would depend on the planner's tables.

## Consequences

- A day plan and its reminders live in different schemas and are not saved together. The plan is saved first, then its reminders are brought into line by a step that is safe to repeat, with at most one reminder per block id. `services/planner` runs that step whenever a plan has changed, so a crash between the two is repaired on its next run. Until it runs, seconds later by default, the reminder of a block just dropped can still fire; and a block that ended before it could run gets no reminder.
- A moved block is a new block: its old reminder is cancelled and a new one is created.
