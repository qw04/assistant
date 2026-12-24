import { Link } from "react-router";

import { shownDay } from "../../shared/time.ts";
import styles from "./calendar.module.css";
import type { ViewProps } from "./columns.tsx";
import { type DayPlan, type HappeningKind, happeningsOf, timeWithin } from "./happenings.ts";
import { Key, KIND_NAMES, KindIcon, OutOfDate } from "./kinds.tsx";
import { addressOf, monthOf } from "./periods.ts";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
/** A day shows this many, and how many more there are. */
const MOST = 3;

/** Each day opens as a whole, because what is in it is too small to press on a phone. */
export function MonthView({ plans, period, today }: ViewProps) {
  const weeks = Array.from({ length: plans.length / WEEKDAYS.length }, (_, week) =>
    plans.slice(week * WEEKDAYS.length, (week + 1) * WEEKDAYS.length),
  );
  return (
    <div className={styles.sections}>
      <table aria-label={period.name} className={styles.month}>
        <thead>
          <tr>
            {WEEKDAYS.map((weekday) => (
              <th key={weekday} scope="col" abbr={weekday}>
                {weekday.slice(0, 3)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeks.map((week) => (
            <tr key={week[0]?.day}>
              {week.map((plan) => (
                <td
                  key={plan.day}
                  data-outside={monthOf(plan.day) !== monthOf(period.first) || undefined}
                >
                  <Link
                    to={addressOf("day", plan.day)}
                    aria-label={shownDay(plan.day)}
                    aria-current={plan.day === today ? "date" : undefined}
                  >
                    {Number(plan.day.slice(-2))}
                  </Link>
                  {plan.out_of_date && <OutOfDate short />}
                  <Inside plan={plan} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <Key />
    </div>
  );
}

function Inside({ plan }: { plan: DayPlan }) {
  const inside: { kind: HappeningKind; title: string; time?: string }[] = [
    ...plan.all_day_events.map(({ title }) => ({ kind: "all-day" as const, title })),
    ...happeningsOf(plan).map((happening) => ({
      kind: happening.kind,
      title: happening.title,
      time: timeWithin(plan, happening),
    })),
  ];
  if (inside.length === 0) return null;
  const more = inside.length - MOST + plan.events_left_out;
  return (
    <ul>
      {inside.slice(0, MOST).map(({ kind, title, time }, place) => (
        <li key={place}>
          <KindIcon kind={kind} />
          <span className={styles.unseen}>{`${KIND_NAMES[kind]}: `}</span>
          <span className={styles.unseenOnPhone}>{title}</span>
          {time !== undefined && <span className={styles.unseen}>{`, ${time}`}</span>}
        </li>
      ))}
      {more > 0 && (
        <li>
          {`+${more.toString()}`}
          <span className={styles.unseenOnPhone}> more</span>
        </li>
      )}
    </ul>
  );
}
