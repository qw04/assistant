# Day plans are submitted, and who makes them is left open

The owner wants a language model to plan the day later, but which model, where it runs and what starts it are not decided, and nothing here should decide them by accident. So the structure for daily planning exists with an empty slot where the planning goes. This replaces ADR 0006, and the fixed placing rules are removed.

- `GET /day-plans/{day}/inputs` gives everything needed to plan a day.
- `PUT /day-plans/{day}` takes the whole plan, checks it and saves it as the next version. A model can use it as a tool call; so can any other client.
- `POST /day-plans/{day}/plan` calls the code plugged into the slot (`day_planner` in `gateway.app.create_app`) with those inputs, and submits the plan it returns: data in the same format as the `PUT`, checked the same way. If that code fails, or its plan is refused, the current plan stays. The slot is empty, so for now this answers 503.

The checks do not trust the caller, plugged in or not: blocks keep to planning hours, breaks and block lengths, don't start in the past, don't overlap a commitment and belong to open tasks that have a duration, and a block that has started or that the owner pinned can't change. Every problem is reported at once and nothing is saved, so the caller can correct the plan and try again. A task may get more time than its duration, because a missed or overrun task needs another block.

## Considered Options

- **Keep the placing rules until a model is chosen**: tasks would still get a time meanwhile, but the owner chose to remove them.
- **One operation per block (add, move, remove)**: smaller calls, but the day passes through half-made states, and each step would need its own version and reminder changes.

## Consequences

- A task waits without a time until a submitted plan includes it.
- Two kinds of version are not submitted. One comes from a check-in, below. In the other, completing, cancelling or deleting a task takes its blocks that haven't started out of each day. That only removes blocks, so it can't break a rule.
- The caller sends the version it worked from. If the day has changed since, the plan is refused, so an old view can't undo a newer plan. Sending the current plan again changes nothing, but it is refused if it now breaks a rule, such as overlapping a commitment added since. If a missed block or an overrun made the day out of date, sending it again makes a version, which says that the plan still holds. A check-in that changes whether the plan holds also makes a version, with the same blocks, so that a plan made without having seen it is refused.
- Restoring an earlier version is a submission like any other: its blocks that haven't started, together with the current ones that have, get the same checks and make a new version.
- Still open: the model, its provider, where it runs, what it is told, and when planning happens. Nothing calls the slot on a timer.
