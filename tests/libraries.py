"""The tables of every domain library, by the library's import name."""

from assistant_journal.models import Base as Journal
from assistant_planner.models import Base as Planner
from assistant_reminders.models import Base as Reminders

LIBRARIES = {
    "assistant_reminders": Reminders.metadata,
    "assistant_journal": Journal.metadata,
    "assistant_planner": Planner.metadata,
}
