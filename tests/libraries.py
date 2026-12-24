"""The tables of every domain library, by the library's import name."""

from assistant_accounts.models import Base as Accounts
from assistant_journal.models import Base as Journal
from assistant_planner.models import Base as Planner
from assistant_reminders.models import Base as Reminders

LIBRARIES = {
    "assistant_accounts": Accounts.metadata,
    "assistant_reminders": Reminders.metadata,
    "assistant_journal": Journal.metadata,
    "assistant_planner": Planner.metadata,
}
