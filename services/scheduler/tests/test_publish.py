import json
import uuid
from datetime import UTC, datetime

import pytest

from assistant_events import ReminderDue
from assistant_observability import configure_logging
from scheduler.publish import log_event


async def test_log_event_writes_the_event_as_json(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    event = ReminderDue(
        event_id=uuid.uuid4(),
        occurred_at=datetime(2027, 1, 9, 9, 0, tzinfo=UTC),
        trace_id="t1",
        reminder_id=uuid.uuid4(),
        user_id="me",
        title="Practise scales",
        due_at=datetime(2027, 1, 9, 9, 0, tzinfo=UTC),
        timezone="Europe/London",
    )
    await log_event(event)
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["event"] == "reminder.due"
    assert line["payload"]["reminder_id"] == str(event.reminder_id)
