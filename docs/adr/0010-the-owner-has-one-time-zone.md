# The owner has one time zone, kept with the planner's settings

Every time is stored as an instant, and shown in the one **Time zone** the **Owner** has chosen. It is a row in the `planner` schema, next to the **Planning rules**, and no longer an environment variable, so it can be changed while everything runs. Whatever depends on a setting reads it in its own transaction, inside `libs/planner`, so the gateway and the planner service can't disagree and no caller passes a time zone in.

A change of zone moves nothing that is already an instant. What is meant by the clock follows it:

| | After a change |
|---|---|
| **Planning hours** | The same time on the new clock |
| Deadlines a **Repeating task** gave its open tasks | The same time on the new clock, unless the owner changed that deadline or it has passed on both clocks |
| Weekly **Commitments**, with their last day and skipped days | Keep the clock of the zone they were added in, or made weekly in |
| Imported events without a zone of their own | Read again in the new zone, by the planner service within about a minute |
| **Blocks**, **Reminders**, everything else | Stay at the same moment |

A day whose plan no longer keeps to the rules is **Out of date**. That is worked out when the day is read, with the code that checks a submitted plan, so a marked plan would be refused if it was submitted again. Only a rule changed since the day was planned can mark it.

## Considered Options

- **Mark days when a setting changes**: the mark would have to be cleared again when the setting is put back, or the block is pinned.
- **Read calendars again inside the request that changes the zone**: no wait, but a slow link would hold the request up. Each calendar notes the zone it was read in instead, so one that was being read during the change is read again too.
- **Use the phone's location or suggest a change**: the owner doesn't want either.

## Consequences

- A change of zone can leave a block outside the day whose plan holds it. That day is then out of date, and until it is planned again no other day's plan can use the block's time. Those days show it under `blocks_of_other_days`.
- Moving to a zone where it is already the next day lets today's repeating tasks lapse, as at any midnight. Changing back doesn't reopen them; the owner can complete them.
- `reminder.due` is now version 2, without a time zone.
- `OWNER_TIMEZONE` is ignored. Until the owner chooses, the zone is Europe/London.
