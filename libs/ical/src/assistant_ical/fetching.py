"""Fetches a calendar from a link the owner gave.

The server connects to wherever the link says, so a link could be aimed at
something only the server can reach. The link's name is looked up once, every
address found must be public, and the connection goes to one of those addresses
without another lookup, which could answer differently.

A private calendar link works like a password. No error raised here contains
it, and the HTTP library's own logging of addresses is turned off.
"""

import asyncio
import logging
import socket
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from ipaddress import IPv4Address, IPv6Network, ip_address

import httpx

MAX_CALENDAR_BYTES = 10_000_000
TIME_LIMIT_SECONDS = 20.0

# Every public IPv6 address is in the first network. The second wraps IPv4 addresses.
_PUBLIC_IPV6 = IPv6Network("2000::/3")
_WRAPPED_IPV4 = IPv6Network("2002::/16")

for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)  # httpx logs each full address

# A lookup goes on after we stop waiting for it. In threads of their own, slow ones only
# hold up other calendars' lookups, not whatever else needs a thread.
_lookups = ThreadPoolExecutor(4, thread_name_prefix="calendar-lookup")

type Resolve = Callable[[str, int], Awaitable[list[str]]]


class CalendarLinkError(Exception):
    """The link can't be used or didn't work. The message is a reason to show the owner."""


async def _look_up(host: str, port: int) -> list[str]:
    found = await asyncio.get_running_loop().run_in_executor(
        _lookups, partial(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    )
    return [str(address[0]) for *_, address in found]


async def fetch_calendar(
    link: str, resolve: Resolve = _look_up, transport: httpx.AsyncBaseTransport | None = None
) -> bytes:
    """What the link holds now. `resolve` and `transport` are for tests."""
    url = _https_url(link)
    try:
        async with asyncio.timeout(TIME_LIMIT_SECONDS):
            addresses = await resolve(url.raw_host.decode("ascii"), url.port or 443)
            if not all(_is_public(address) for address in addresses):
                raise CalendarLinkError("the link leads to a private network, so it isn't used")
            # trust_env off: a proxy would look the name up again.
            async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
                return await _get_from_any(client, url, addresses)
    except TimeoutError, httpx.TimeoutException:
        raise CalendarLinkError("the calendar took too long to answer") from None
    except OSError, UnicodeError, httpx.HTTPError:
        raise CalendarLinkError("the calendar couldn't be reached") from None


def _https_url(link: str) -> httpx.URL:
    """`webcal://` is how calendar apps write a link to subscribe to."""
    try:
        url = httpx.URL(link)
        if url.scheme == "webcal":
            url = url.copy_with(scheme="https")
        if url.scheme == "https" and url.host:
            return url
    except httpx.InvalidURL, UnicodeError:  # the second is for a malformed international name
        pass
    raise CalendarLinkError("the link must be a web address that starts with https://")


def _is_public(address: str) -> bool:
    ip = ip_address(address)
    if isinstance(ip, IPv4Address):
        return ip.is_global and not ip.is_multicast
    return ip.is_global and ip in _PUBLIC_IPV6 and ip not in _WRAPPED_IPV4


async def _get_from_any(client: httpx.AsyncClient, url: httpx.URL, addresses: list[str]) -> bytes:
    for address in addresses[:-1]:
        try:
            return await _get(client, url, address)
        except httpx.ConnectError, httpx.ConnectTimeout:
            continue
    return await _get(client, url, addresses[-1])


async def _get(client: httpx.AsyncClient, url: httpx.URL, address: str) -> bytes:
    async with client.stream(
        "GET",
        url.copy_with(host=address),
        headers={
            "Host": url.netloc.decode("ascii"),
            "Accept": "text/calendar",
            "Accept-Encoding": "identity",
        },
        # The certificate must be the named site's, though the connection is to an address.
        extensions={"sni_hostname": url.raw_host.decode("ascii")},
        follow_redirects=False,
    ) as response:
        if response.is_redirect:
            raise CalendarLinkError("the link sends us to another address; use that one instead")
        if response.status_code != httpx.codes.OK:
            raise CalendarLinkError(f"the calendar answered with error {response.status_code}")
        if response.headers.get("Content-Encoding", "identity") != "identity":
            # A few compressed bytes can unpack to more than fits in memory.
            raise CalendarLinkError("the calendar came compressed, which isn't supported")
        content = bytearray()
        async for chunk in response.aiter_raw():
            content += chunk
            if len(content) > MAX_CALENDAR_BYTES:
                raise CalendarLinkError("the calendar is too big to import")
        return bytes(content)
