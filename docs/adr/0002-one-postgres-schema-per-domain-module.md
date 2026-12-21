# One Postgres, one schema per domain module

All data lives in one Postgres instance (one RDS instance on AWS, to keep cost down), with one schema per domain module, and only that module's library may read or write its schema. The rule is per domain module, not per process: the reminders schema is owned by `libs/reminders`, which both the gateway (HTTP) and the scheduler (clock) use, because they are two entry points to the same domain rather than two domains.

## Considered Options

- **A database per service**: cleaner isolation, but one RDS instance per service costs money for no benefit at this size, and the gateway and scheduler would need an API or a queue just to share reminders.
- **Scheduler calls the gateway over HTTP to claim due reminders**: keeps one owner process, but adds a network hop and an internal API to the hottest path for no gain.

## Consequences

Moving a module to its own database later is a connection-string change, because no other module touches its tables.
