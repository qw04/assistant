"""Reads a calendar within limits on time, memory, number of events and size of the answer.

A repeat rule can take far longer to work out than its size suggests, and code
that is busy can't be stopped from inside its own process. So the reading
happens in a separate process that is stopped when time runs out.
"""

import pickle
import resource
import sys
from datetime import date
from multiprocessing import get_context
from multiprocessing.connection import Connection
from zoneinfo import ZoneInfo

from assistant_ical.reading import CalendarReading, UnreadableCalendar, read_calendar

MAX_EVENTS = 5_000
# Each of these has a reason that is kept and shown.
_MAX_UNREADABLE = 500
# The process that asks has no memory limit of its own, so what it is sent has one.
_MAX_ANSWER_BYTES = 5_000_000
_MEMORY_BYTES = 2**30

# A fresh interpreter: copying a process that has threads and connections isn't safe.
_processes = get_context("spawn")


def read_calendar_within(
    seconds: float, content: bytes, zone: ZoneInfo, first_day: date, last_day: date
) -> CalendarReading:
    """As `read_calendar`, but raises UnreadableCalendar when it goes over a limit.

    Blocks until done, so call it from a thread in async code.
    """
    answers, answer_here = _processes.Pipe(duplex=False)
    process = _processes.Process(
        target=_read, args=(answer_here, content, zone, first_day, last_day), daemon=True
    )
    process.start()
    answer_here.close()
    try:
        if not answers.poll(seconds):
            raise UnreadableCalendar("it takes too long to read")
        answer: CalendarReading | UnreadableCalendar = answers.recv()
    except EOFError:  # it stopped without answering
        raise UnreadableCalendar("reading it went wrong, perhaps because it is too big") from None
    else:
        process.join(1)  # it has nothing left to do, so let it finish by itself
    finally:
        process.kill()
        process.join()
        answers.close()
    if isinstance(answer, UnreadableCalendar):
        raise answer
    return answer


def _read(
    answer_here: Connection, content: bytes, zone: ZoneInfo, first_day: date, last_day: date
) -> None:
    if sys.platform == "linux":  # macOS refuses this limit
        resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_BYTES, _MEMORY_BYTES))
    answer: CalendarReading | UnreadableCalendar
    try:
        answer = read_calendar(content, zone, first_day, last_day)
        if len(answer.events) > MAX_EVENTS:
            raise UnreadableCalendar(f"it has too many events: at most {MAX_EVENTS:,} fit")
        if len(answer.unreadable) > _MAX_UNREADABLE:
            raise UnreadableCalendar("it has too many events that can't be understood")
    except UnreadableCalendar as error:
        answer = error
    if len(pickle.dumps(answer)) > _MAX_ANSWER_BYTES:
        answer = UnreadableCalendar("its events hold too much text")
    answer_here.send(answer)
