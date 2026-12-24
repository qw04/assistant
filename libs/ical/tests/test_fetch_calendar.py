"""Fetching a calendar link: what is refused, and that the link stays secret."""

import asyncio
import gzip
import logging
import socket
import threading
import traceback
from collections.abc import AsyncIterator, Callable

import httpx
import pytest

from assistant_ical.fetching import MAX_CALENDAR_BYTES, CalendarLinkError, fetch_calendar

LINK = "https://calendar.example.com:8443/private-s3cret/basic.ics?key=s3cret"
PUBLIC = "93.184.215.14"
PUBLIC_V6 = "2606:2800:21f:cb07:6820:80da:af6b:8b2c"

type Respond = Callable[[httpx.Request], httpx.Response]


def ok(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, stream=httpx.ByteStream(b"BEGIN:VCALENDAR"))


async def fetch(link: str = LINK, *addresses: str, respond: Respond = ok) -> bytes:
    """Fetch `link` as if its name led to `addresses`."""

    async def resolve(_host: str, _port: int) -> list[str]:
        return list(addresses or [PUBLIC])

    return await fetch_calendar(link, resolve=resolve, transport=httpx.MockTransport(respond))


async def test_it_connects_to_the_address_it_checked_but_as_the_named_site() -> None:
    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok(request)

    assert await fetch(respond=respond) == b"BEGIN:VCALENDAR"
    [request] = seen
    # A second name lookup could give a private address, so there must not be one.
    assert request.url.host == PUBLIC
    assert request.url.raw_path == b"/private-s3cret/basic.ics?key=s3cret"
    assert request.headers["host"] == "calendar.example.com:8443"
    assert request.extensions["sni_hostname"] == "calendar.example.com"


async def test_slow_lookups_leave_threads_for_other_work(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()

    def slow(*_: object, **__: object) -> list[object]:
        release.wait(10)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    monkeypatch.setattr("assistant_ical.fetching.TIME_LIMIT_SECONDS", 0.05)
    try:
        # More than Python's shared pool has at most.
        tries = await asyncio.gather(
            *(fetch_calendar(LINK) for _ in range(40)), return_exceptions=True
        )
        assert {str(error) for error in tries} == {"the calendar took too long to answer"}
        async with asyncio.timeout(2):
            assert await asyncio.to_thread(lambda: "free") == "free"
    finally:
        release.set()


async def test_a_webcal_link_is_fetched_over_https() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.scheme == "https"
        return ok(request)

    assert await fetch("webcal://p01.example.com/published/1", respond=respond)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.3.4",
        "192.168.1.1",
        "100.64.0.1",
        "169.254.169.254",  # where AWS keeps a server's credentials
        "0.0.0.1",  # 0.x.x.x means "this machine"
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "::",
        "fd00:ec2::254",
        "fe80::1%eth0",
        "ff02::1",
        "::ffff:10.0.0.5",  # the rest are ways to write a private IPv4 address in IPv6
        "64:ff9b::a00:5",
        "2002:a00:5::1",
    ],
)
async def test_a_link_to_a_private_address_is_refused(address: str) -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        raise AssertionError("must not connect")

    for addresses in ([address], [PUBLIC, address]):
        with pytest.raises(CalendarLinkError, match="private network"):
            await fetch(LINK, *addresses, respond=respond)


@pytest.mark.parametrize(
    "link", ["https://127.0.0.1/a.ics", "https://localhost/a.ics", "https://[::1]/a.ics"]
)
async def test_a_private_address_is_refused_with_the_real_name_lookup(link: str) -> None:
    with pytest.raises(CalendarLinkError, match="private network"):
        await fetch_calendar(link)


@pytest.mark.parametrize(
    "link",
    [
        "http://calendar.example.com/a.ics",
        "file:///etc/passwd",
        "ftp://example.com/a.ics",
        "calendar.example.com/a.ics",
        "https://",
        "https://exa mple.com:port/",
        "https://xn--/a.ics",
        "",
    ],
)
async def test_only_https_links_are_fetched(link: str) -> None:
    with pytest.raises(CalendarLinkError, match="https://"):
        await fetch(link)


async def test_a_redirect_is_not_followed() -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://169.254.169.254/"})

    with pytest.raises(CalendarLinkError, match="another address"):
        await fetch(respond=respond)


async def test_a_calendar_that_is_too_big_is_given_up_on() -> None:
    megabytes: list[int] = []

    class Endless(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            for number in range(1000):
                megabytes.append(number)
                yield bytes(1_000_000)

    with pytest.raises(CalendarLinkError, match="too big"):
        await fetch(respond=lambda _: httpx.Response(200, stream=Endless()))
    assert len(megabytes) == MAX_CALENDAR_BYTES // 1_000_000 + 1


async def test_a_compressed_calendar_is_never_unpacked() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["accept-encoding"] == "identity"
        packed = gzip.compress(gzip.compress(bytes(50_000_000)))
        headers = {"content-encoding": "gzip, gzip"}
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(packed))

    with pytest.raises(CalendarLinkError, match="compressed"):
        await fetch(respond=respond)


async def test_a_site_that_never_finishes_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    class Dripping(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            while True:
                yield b"x"
                await asyncio.sleep(0.01)

    monkeypatch.setattr("assistant_ical.fetching.TIME_LIMIT_SECONDS", 0.05)
    with pytest.raises(CalendarLinkError, match="too long"):
        await fetch(respond=lambda _: httpx.Response(200, stream=Dripping()))


async def test_another_address_is_tried_when_one_does_not_answer() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == PUBLIC_V6:
            raise httpx.ConnectError("no route", request=request)
        return ok(request)

    assert await fetch(LINK, PUBLIC_V6, PUBLIC, respond=respond)


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url}", request=request)


@pytest.mark.parametrize(
    ("respond", "reason"),
    [
        (lambda _: httpx.Response(404), "error 404"),
        (_unreachable, "couldn't be reached"),
    ],
)
async def test_a_failure_says_why_and_the_link_is_never_logged(
    respond: Respond, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await fetch()  # a success logs nothing about the link either
    with pytest.raises(CalendarLinkError, match=reason) as failure:
        await fetch(respond=respond)
    printed = "".join(traceback.format_exception(failure.value))
    assert "s3cret" not in caplog.text + printed


async def test_a_name_that_does_not_exist() -> None:
    async def resolve(_host: str, _port: int) -> list[str]:
        raise socket.gaierror("not known")

    with pytest.raises(CalendarLinkError, match="couldn't be reached"):
        await fetch_calendar(LINK, resolve=resolve, transport=httpx.MockTransport(ok))
