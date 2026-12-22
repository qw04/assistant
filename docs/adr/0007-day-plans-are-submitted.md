# Day plans are submitted, and who makes them is left open

The owner wants a language model to do the planning, but which model, where it runs and what starts it are not decided, and nothing here should decide them by accident. So the backend makes no plan of its own. It offers one operation, `PUT /day-plans/{day}`, that takes the whole plan for a day, checks it, and saves it as the next version. A model can use it as a tool call; so can any other client. This replaces ADR 0006, and the fixed placing rules are removed.

The checks do not trust the caller: blocks stay inside planning hours, keep a break apart, don't start in the past, belong to real tasks and don't exceed the time a task needs, and a block that has started can't change. Every problem is reported at once and nothing is saved, so the caller can correct the plan and try again.

## Considered Options

- **Keep the placing rules until a model is chosen**: tasks would still get a time meanwhile, but the owner chose to remove them.
- **One operation per block (add, move, remove)**: smaller calls, but the day passes through half-made states, and each step would need its own version and reminder changes.

## Consequences

- A task waits without a time until a submitted plan includes it.
- The caller sends the version it worked from. If the day has changed since, the plan is refused, so an old view can't undo a newer plan. Sending the current plan again changes nothing.
- Still open: the model, its provider, where it runs, what it is told, and when planning happens.
