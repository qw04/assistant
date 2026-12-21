import structlog

from assistant_events import ReminderDue

log = structlog.get_logger()


async def log_event(event: ReminderDue) -> None:
    """Stand-in publisher until the notifier and a queue exist: write the event to the log."""
    log.info(event.type, payload=event.model_dump(mode="json"))
