"""Reads a calendar within limits on time, memory and number of events.

A repeat rule can take far longer to work out than its size suggests, and code
that is busy can't be stopped from inside its own process. So the reading
happens in a separate process that is stopped when time runs out.
"""

import resource
import sys
from datetime import date
from multiprocessing import get_context
from multiprocessing.connection import Connection
from zoneinfo import ZoneInfo

from assistant_ical.reading import CalendarReading, UnreadableCalendar, read_calendar

MAX_EVENTS = 20_000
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
        if len(answer.events) + len(answer.unreadable) > MAX_EVENTS:
            answer = UnreadableCalendar("it has too many events")
    except UnreadableCalendar as error:
        answer = error
    answer_here.send(answer)
