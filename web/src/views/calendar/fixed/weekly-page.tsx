import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { Loaded } from "../../../shared/loaded.tsx";
import { Page } from "../../../shared/page.tsx";
import { shownDay } from "../../../shared/time.ts";
import styles from "../calendar.module.css";
import { Span } from "../span.tsx";
import { eventAddress, type FixedEvent, fixedEventsQuery } from "./events.ts";

/** Every weekly event, also one with no week left in the calendar to open it from. */
export function WeeklyEventsPage() {
  const events = useQuery(fixedEventsQuery);
  return (
    <Page title="Weekly events">
      <Link to="/calendar">Calendar</Link>
      <p>The fixed events that you added and that happen every week.</p>
      <Loaded from={events}>
        {(all) => {
          const weekly = all.filter(({ repeats }) => repeats !== null);
          if (weekly.length === 0) return <p>None yet.</p>;
          return (
            <ul aria-label="Weekly events" className={styles.rows}>
              {weekly.map((event) => (
                <li key={event.id} className={styles.row}>
                  <div className={styles.section}>
                    <Link to={eventAddress(event.id)}>{event.title}</Link>
                    <p className={styles.quiet}>
                      First <Span startsAt={event.starts_at} endsAt={event.ends_at} />
                      {event.last_day !== null && `, until ${shownDay(event.last_day)}`}
                      {skippedWeeks(event)}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          );
        }}
      </Loaded>
    </Page>
  );
}

function skippedWeeks({ skipped_days: { length } }: FixedEvent): string {
  if (length === 0) return "";
  return length === 1 ? " · 1 week skipped" : ` · ${length.toString()} weeks skipped`;
}
