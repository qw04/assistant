"""Event contracts shared between services.

Every event carries a type, a schema version, an id that consumers use to drop
duplicates, when it happened and the trace it belongs to. Large payloads are
never put in an event; send a key to where they are stored instead.
"""

from assistant_events.base import Event
from assistant_events.reminders import ReminderDue, ReminderDueV1

__all__ = ["Event", "ReminderDue", "ReminderDueV1"]
