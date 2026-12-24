import { Link } from "react-router";

import styles from "./calendar.module.css";
import { WEEKLY_EVENTS_ADDRESS, newEventAddress } from "./fixed/events.ts";
import { IMPORTED_ADDRESS } from "./imported/calendars.ts";

/** Leads from the calendar to what fills it. A new event starts out on `day`. */
export function WaysOn({ day }: { day: string }) {
  return (
    <p className={styles.waysOn}>
      <Link to={newEventAddress(day)}>Add an event</Link>
      <Link to={WEEKLY_EVENTS_ADDRESS}>Weekly events</Link>
      <Link to={IMPORTED_ADDRESS}>
        Imported<span className={styles.unseenOnPhone}>&nbsp;calendars</span>
      </Link>
    </p>
  );
}
