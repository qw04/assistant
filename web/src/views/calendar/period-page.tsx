import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../frame/problem-pages.tsx";
import { Loaded } from "../../shared/loaded.tsx";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import styles from "./calendar.module.css";
import { DayView, WeekView } from "./columns.tsx";
import { daysQuery, useToday } from "./data.ts";
import { MonthView } from "./month-view.tsx";
import {
  addDays,
  addressOf,
  dayNamed,
  type PeriodKind,
  KINDS,
  type Period,
  periodOf,
} from "./periods.ts";
import { WaysOn } from "./ways-on.tsx";

/** The pages that always show the day, week or month it is now. */
const NOW: Record<PeriodKind, { title: string; link: string; address: string }> = {
  day: { title: "Calendar", link: "Today", address: "/calendar" },
  week: { title: "This week", link: "This week", address: "/calendar/week" },
  month: { title: "This month", link: "This month", address: "/calendar/month" },
};
const NAMES: Record<PeriodKind, string> = { day: "Day", week: "Week", month: "Month" };
const VIEWS = { day: DayView, week: WeekView, month: MonthView };

/** A day, week or month: the one in the address or, without one, the one it is now. */
export function PeriodPage({ kind }: { kind: PeriodKind }) {
  const { named } = useParams();
  const today = useToday();
  const settings = useQuery(settingsQuery);
  const asked = named === undefined ? undefined : dayNamed(kind, named);
  if (named !== undefined && asked === undefined) return <UnknownPage />;

  const day = asked ?? today;
  const period = day === undefined ? undefined : periodOf(kind, day);
  const nearest = period && nearestDay(period, today);
  return (
    <Page title={asked === undefined || !period ? NOW[kind].title : period.name} wide>
      {period && nearest !== undefined ? (
        <>
          {asked === undefined && <p className={styles.now}>{period.name}</p>}
          <Moves kind={kind} period={period} near={nearest} />
          <WaysOn day={nearest} />
          <Days kind={kind} period={period} today={today} />
        </>
      ) : (
        <Loaded from={settings}>{() => null}</Loaded>
      )}
    </Page>
  );
}

interface Props {
  kind: PeriodKind;
  period: Period;
  today: string | undefined;
}

/** Today, if it is in the period, and otherwise its first day. */
function nearestDay({ first, last }: Period, today: string | undefined): string {
  return today !== undefined && today >= first && today <= last ? today : first;
}

/** From this week, "Day" opens `near`, which is today, rather than Monday. */
function Moves({ kind, period, near }: Omit<Props, "today"> & { near: string }) {
  return (
    <nav aria-label="Calendar" className={styles.moves}>
      <ul>
        {KINDS.map((each) => (
          <li key={each}>
            <Link to={addressOf(each, near)} aria-current={each === kind ? "page" : undefined}>
              {NAMES[each]}
            </Link>
          </li>
        ))}
      </ul>
      <ul>
        <li>
          <Link to={addressOf(kind, addDays(period.first, -1))} aria-label={`Previous ${kind}`}>
            Previous
          </Link>
        </li>
        <li>
          <Link to={NOW[kind].address}>{NOW[kind].link}</Link>
        </li>
        <li>
          <Link to={addressOf(kind, addDays(period.last, 1))} aria-label={`Next ${kind}`}>
            Next
          </Link>
        </li>
      </ul>
    </nav>
  );
}

function Days({ kind, period, today }: Props) {
  const { days } = period;
  const plans = useQuery(daysQuery(days[0] ?? period.first, days.at(-1) ?? period.last));
  const View = VIEWS[kind];
  return (
    <Loaded from={plans}>
      {(loaded) => <View plans={loaded} period={period} today={today} />}
    </Loaded>
  );
}
