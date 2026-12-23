# Repeating tasks are added a week ahead, and lapse when the next one comes

Each **Occurrence** of a **Repeating task** is a row in `tasks`, so everything that works on a **Task** works on it, and changing or skipping one can't touch another. The planner service adds them for today and the six days after, which lets a day be planned, changed or skipped before it comes. An occurrence's id comes from the repeating task and the day, so any number of copies can run, and one that was skipped or deleted doesn't come back.

An occurrence waits from its own day until the next one's. If it still needs time then, and has no block to come, it is closed as **Lapsed**. That covers a block whose **Check-in** says it didn't start, and an occurrence that was never planned. If its planned time is over but there is no check-in, nothing is assumed: it stays open, no longer asks for time, and lapses if the owner says later that it was missed. A lapsed one can still be completed, because the owner may have done it without a plan.

## Considered Options

- **Don't add the next one while one is open**: nothing would close by itself, but one unanswered block would stop a daily task for good, and a change to one day would carry over to the next.
- **Work occurrences out when a day is read**, as for commitments: no rows until needed, but each change, skip, block and check-in needs a row to point at.
- **Cancel the ones left behind**: no new status, but the history couldn't tell what the owner skipped from what was missed.

## Consequences

- Days that pass while the planner service is down get no task.
- A plan may still put an occurrence on another day: the checks don't refuse it, because when to do it is for whoever makes the plan (ADR 0007).
- Correcting a **Check-in** doesn't bring a lapsed one back; the owner can complete it.
- A repeating task follows the time zone the owner has set now, unlike a weekly **Commitment**, which keeps the one it was added in, or made weekly in. This is a default the owner hasn't confirmed. Deadlines are saved up to a week ahead, so changing the zone works those out again (ADR 0010).
- A repeating task can be stopped but not edited. Stopping deletes its open occurrences that nothing was done on.
