"""What the owner can set. `gateway.settings` is how this service itself is set up."""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from assistant_planner.rules import InvalidRulesError
from assistant_planner.settings_store import SettingsStore
from gateway.auth import Owner
from gateway.schemas import SettingsEditIn, SettingsOut

router = APIRouter(prefix="/settings", tags=["settings"])


def _owner_settings(request: Request) -> SettingsStore:
    store: SettingsStore = request.app.state.owner_settings
    return store


OwnerSettings = Annotated[SettingsStore, Depends(_owner_settings)]
_REFUSED: dict[int | str, dict[str, Any]] = {
    422: {"description": "A value is wrong, or they don't make sense together. Nothing is saved"}
}


@router.get("")
async def get_settings(owner: Owner, settings: OwnerSettings) -> SettingsOut:
    """Your time zone, planning hours, breaks and block lengths."""
    return SettingsOut.of(await settings.get(owner))


@router.patch("", responses=_REFUSED)
async def change_settings(
    body: SettingsEditIn, owner: Owner, settings: OwnerSettings, request: Request
) -> SettingsOut:
    """Change the settings you send; the others stay as they are.

    No block moves. A day whose plan breaks a new rule says that it is out of date
    and which block breaks it.

    After a change of time zone, planning hours and the deadlines of repeating tasks
    keep to the new clock. Weekly commitments keep to the clock they were added in.
    Everything else stays at the same moment, except that imported events without a
    time zone of their own are read again within about a minute.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    try:
        changed = await settings.change(
            owner,
            timezone=body.timezone,
            hours=body.weekday_hours(),
            rules=body.rules(),
            now=clock(),
        )
    except InvalidRulesError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            [{"type": "settings", "loc": ["body"], "msg": str(exc)}],
        ) from None
    return SettingsOut.of(changed)
