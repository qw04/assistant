import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { Loaded } from "../../../shared/loaded.tsx";
import { settingsQuery, When } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import styles from "../calendar.module.css";
import { Span } from "../span.tsx";
import {
  eventAddress,
  type FixedEvent,
  fixedEventsQuery,
  skippedWeeks,
  startOn,
} from "./events.ts";

/** Every weekly event, also one with no week left in the calendar to open it from. */
export function WeeklyEventsPage() {
  const events = useQuery(fixedEventsQuery);
  const settings = useQuery(settingsQuery); // so that no row moves once its times are known
  return (
    <Page title="Weekly events">
      <Link to="/calendar">Calendar</Link>
      <p>The fixed events that you added and that happen every week.</p>
      <Loaded from={settings}>
        {() => (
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
                          {event.last_day !== null && (
                            <>
                              , until <When at={startOn(event, event.last_day)} show="day" />
                            </>
                          )}
                          {howManySkipped(event)}
                        </p>
                      </div>
                    </li>
                  ))}
                </ul>
              );
            }}
          </Loaded>
        )}
      </Loaded>
    </Page>
  );
}

function howManySkipped(event: FixedEvent): string {
  const { length } = skippedWeeks(event);
  if (length === 0) return "";
  return length === 1 ? " · 1 week skipped" : ` · ${length.toString()} weeks skipped`;
}
