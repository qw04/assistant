"""Slowing down whoever tries to sign in again and again."""

from collections.abc import Callable
from datetime import datetime, timedelta
from ipaddress import IPv6Address, IPv6Network, ip_address

from fastapi import Request

# Signing in takes two requests: to Google and back.
REQUESTS_ALLOWED = 20
WINDOW = timedelta(minutes=15)


class SignInLimit:
    """Counts requests by network address, in memory, so nothing about anyone is kept.

    Each copy of the gateway counts for itself.
    """

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, datetime]] = {}

    def is_too_often(self, address: str, now: datetime) -> bool:
        """Count a request, and say whether it is one too many."""
        self._counts = {a: used for a, used in self._counts.items() if used[1] > now}
        sender = _sender(address)
        used, until = self._counts.get(sender, (0, now + WINDOW))
        if used >= REQUESTS_ALLOWED:
            return True
        self._counts[sender] = (used + 1, until)
        return False


def _sender(address: str) -> str:
    """One home or phone has a whole /64 of IPv6 addresses to send from."""
    try:
        ip = ip_address(address)
    except ValueError:
        return address
    return str(IPv6Network((ip, 64), strict=False)) if isinstance(ip, IPv6Address) else address


def is_too_often(request: Request) -> bool:
    """Whether whoever sent this has tried to sign in too often."""
    limit: SignInLimit = request.app.state.sign_in_limit
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return limit.is_too_often(request.client.host if request.client else "", clock())
