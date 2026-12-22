"""What the owner has set, and reading it.

Everything that depends on it reads it here, in its own transaction, so the gateway
and the planner service always use the same values.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, time
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from sqlalchemy.ext.asyncio import AsyncSession

from assistant_planner.models import SettingsRow
from assistant_planner.rules import DayRules, Hours, PlanningRules, Weekday


@dataclass(frozen=True)
class PlannerSettings:
    """The defaults hold until the owner first changes something.

    `change_number` is None until then.
    """

    timezone: str = "Europe/London"
    rules: PlanningRules = field(default_factory=PlanningRules)
    change_number: int | None = None

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def on(self, day: date) -> DayRules:
        return DayRules(day, self.rules, self.zone)


@cache
def _timezones() -> frozenset[str]:
    # Not real ones: the first is wherever the machine is set to, the second a placeholder.
    return frozenset(available_timezones() - {"localtime", "Factory"})


def is_timezone(name: str) -> bool:
    """Whether it is an IANA time zone name, such as Europe/London."""
    return name in _timezones()


async def current_settings(session: AsyncSession, user_id: str) -> PlannerSettings:
    row = await session.get(SettingsRow, user_id)
    if row is None:
        return PlannerSettings()
    return PlannerSettings(
        timezone=row.timezone,
        rules=PlanningRules(
            hours=_hours_from(row.planning_hours),
            break_minutes=row.break_minutes,
            min_block_minutes=row.min_block_minutes,
            max_block_minutes=row.max_block_minutes,
        ),
        change_number=row.change_number,
    )


def _hours_from(saved: Mapping[str, dict[str, str] | None]) -> dict[Weekday, Hours | None]:
    return {
        Weekday(name): None
        if hours is None
        else Hours(time.fromisoformat(hours["start"]), time.fromisoformat(hours["end"]))
        for name, hours in saved.items()
    }


def saved_hours(hours: Mapping[Weekday, Hours | None]) -> dict[str, dict[str, str] | None]:
    """How `SettingsRow` keeps planning hours."""
    return {
        weekday.value: None
        if h is None
        else {"start": h.start.isoformat(), "end": h.end.isoformat()}
        for weekday, h in hours.items()
    }
