# Imported events are kept for a year ahead, with the calendar's own times

A repeating event in someone's calendar can have no end, exceptions, moved dates and another time zone, which our weekly **Commitment** can't express. So a reading of the calendar works out each date, and each is kept as its own row with the times the calendar gives. The rows reach 366 days ahead, and the planner service reads every **Imported calendar** again each hour, which also moves that year along.

- Each row's id comes from the calendar, the event's own id and the date its rule gave it, so reading again changes rows instead of adding more. Days that are over are left as they were.
- A file is kept so it can be read again. A link is fetched again, and if that fails, the rows are the last good copy.
- Reading happens in a separate process with limits on time and memory, because a small hostile file can take very long to work out.
- A calendar can hold 5,000 events in its year, and an account 20 calendars with 20,000 events together, days that are over included. A reading that goes over is refused and says why, and what was there stays. Titles and the events' own ids are cut to a limit before they leave that process.
- At most two calendars are read at once in a service, and the planner service reads due ones again one at a time, so only one is in memory. Accounts take turns. In the gateway, an account's imports wait for each other before their files are taken in.
- A day is given with at most 100 commitments and 100 all-day events, the owner's own commitments first, and says how many it leaves out. Those still block time.
- A link's name is looked up once, every address found must be public, and the connection goes to one of those. Redirects aren't followed.

## Considered Options

- **Work events out from the kept content whenever a day is asked for**: no horizon, but every read of a day and every plan check would parse whole calendars, with a hostile one inside the owner's lock.
- **Turn events into our own commitments**: one kind of row, but each date would be listed among the owner's own, and only weekly repeats fit.

## Consequences

- A day more than a year away doesn't show imported events yet. `read_until` says how far they go. When the year reaches a day already planned, a clash marks it out of date.
- A link is stored as it was given, protected by access to the database and its encryption at rest, because the service must be able to use it. It is never logged or returned, and it is erased when the calendar is deleted.
