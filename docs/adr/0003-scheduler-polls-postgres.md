# The scheduler polls Postgres instead of using a queue

The scheduler finds due reminders by polling Postgres every few seconds with `SELECT ... FOR UPDATE SKIP LOCKED`, so any number of scheduler copies can run and each due reminder is claimed by exactly one (checked in `docs/models/reminder-lifecycle/`). A `reminder.due` event is published inside the claiming transaction, before commit; if the commit then fails the reminder fires again with the same `event_id` (derived from the reminder id and its schedule version), and consumers drop the duplicate. This is at-least-once delivery with a deduplication key, chosen because nothing needs a queue yet.

## Considered Options

- **EventBridge Scheduler, one schedule per reminder**: exact timing with no polling, but every create, snooze and cancel must also update AWS, and local development needs an emulator.
- **SQS delay queues**: delays are capped at 15 minutes, so long-range reminders still need a poller.

When the notifier arrives, the publisher changes from a log line to SNS/SQS; the event shape stays the same.
