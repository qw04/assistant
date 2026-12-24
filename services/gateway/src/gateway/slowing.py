"""Slowing down whoever tries to sign in again and again."""

from collections.abc import Callable
from datetime import datetime, timedelta
from ipaddress import IPv6Address, IPv6Network, ip_address

from fastapi import HTTPException, Request, status

# Signing in takes two requests: to Google and back.
REQUESTS_ALLOWED = 20
WINDOW = timedelta(minutes=15)


class SignInLimit:
    """Counts requests by network address, in memory, so nothing about anyone is kept.

    Each copy of the gateway counts for itself.
    """

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, datetime]] = {}

    def wait(self, address: str, now: datetime) -> timedelta | None:
        """Count a request. How long to wait if it is one too many."""
        self._counts = {a: count for a, count in self._counts.items() if count[1] > now}
        sender = _sender(address)
        used, until = self._counts.get(sender, (0, now + WINDOW))
        if used >= REQUESTS_ALLOWED:
            return until - now
        self._counts[sender] = (used + 1, until)
        return None


def _sender(address: str) -> str:
    """One home or phone has a whole /64 of IPv6 addresses to send from."""
    try:
        ip = ip_address(address)
    except ValueError:
        return address
    return str(IPv6Network((ip, 64), strict=False)) if isinstance(ip, IPv6Address) else address


def slow_down(request: Request) -> None:
    """429 for someone who has tried to sign in too often."""
    limit: SignInLimit = request.app.state.sign_in_limit
    clock: Callable[[], datetime] = request.app.state.planner_clock
    wait = limit.wait(request.client.host if request.client else "", clock())
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many attempts to sign in; try again later",
            headers={"Retry-After": str(int(wait.total_seconds()) + 1)},
        )
