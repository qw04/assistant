import type { CSSProperties } from "react";
import { Link } from "react-router";

import { When } from "../../shared/owner-time.tsx";
import styles from "./calendar.module.css";
import {
  allDayAddress,
  blockAddress,
  type DayPlan,
  type MinuteSpan,
  hoursIn,
  hoursToDraw,
  isWithin,
  type Placed,
  placedIn,
  timeWithin,
} from "./happenings.ts";
import { Key, KIND_NAMES, KindIcon, OutOfDate } from "./kinds.tsx";
import { addressOf, type Period, shortDay } from "./periods.ts";
import { type ColumnDrag, PlanByHand } from "./planning/plan-by-hand.tsx";
import { versionsAddress } from "./planning/versions-page.tsx";

export interface ViewProps {
  plans: DayPlan[];
  period: Period;
  today: string | undefined;
}

export function DayView({ plans, today }: ViewProps) {
  return plans.map(columnOf).map(({ plan, placed }) => (
    <div key={plan.day} className={styles.dayView}>
      <WhyOutOfDate plan={plan} />
      {hoursIn(plan) !== 24 && (
        <p>{`The clocks change on this day, so it has ${hoursIn(plan).toString()} hours.`}</p>
      )}
      <ElsewhereOnTheClock plan={plan} />
      <AllDay plan={plan} />
      {isEmpty(plan, placed) && <p className={styles.quiet}>Nothing is on this day.</p>}
      {plan.events_left_out > 0 && (
        <p>{`This day has too many events to show them all. Left out: ${plan.events_left_out.toString()}.`}</p>
      )}
      {plan.version > 1 && <Link to={versionsAddress(plan.day)}>Earlier versions of this day</Link>}
      <PlanByHand plan={plan} today={today}>
        {(drag, hours) => {
          const drawn = hours ? [...placed, hours] : placed;
          return (
            <div className={styles.dayColumns} style={hoursStyle(drawn)}>
              <Hours placed={drawn} />
              <Timed plan={plan} placed={placed} drag={drag} />
            </div>
          );
        }}
      </PlanByHand>
      <Key />
    </div>
  ));
}

/** Seven columns on a laptop. On a phone, which is too narrow for them, one list a day. */
export function WeekView({ plans, today }: ViewProps) {
  const columns = plans.map(columnOf);
  const all = columns.flatMap(({ placed }) => placed);
  return (
    <div className={styles.sections}>
      <div className={styles.week} style={hoursStyle(all)}>
        <Hours placed={all} />
        {columns.map(({ plan, placed }) => (
          <section key={plan.day} aria-labelledby={`day-${plan.day}`} className={styles.weekday}>
            <div className={styles.dayHeading}>
              <h2 id={`day-${plan.day}`}>
                <Link
                  to={addressOf("day", plan.day)}
                  aria-current={plan.day === today ? "date" : undefined}
                >
                  {shortDay(plan.day)}
                </Link>
              </h2>
              {plan.day === today && <span className={styles.quiet}>Today</span>}
              {plan.out_of_date && <OutOfDate />}
              {plan.events_left_out > 0 && (
                <span
                  className={styles.quiet}
                >{`${plan.events_left_out.toString()} more left out`}</span>
              )}
            </div>
            <AllDay plan={plan} />
            {isEmpty(plan, placed) && <p className={styles.nothing}>Nothing</p>}
            <Timed plan={plan} placed={placed} />
          </section>
        ))}
      </div>
      <Key />
    </div>
  );
}

const columnOf = (plan: DayPlan) => ({ plan, placed: placedIn(plan) });

const isEmpty = (plan: DayPlan, placed: Placed[]) =>
  placed.length === 0 && plan.all_day_events.length === 0;

function WhyOutOfDate({ plan }: { plan: DayPlan }) {
  if (!plan.out_of_date) return null;
  return (
    <section aria-label="Out of date" className={styles.notice}>
      <OutOfDate />
      <p>This day’s plan no longer holds. Nothing moves until it is planned again.</p>
      <ul>
        {plan.out_of_date_reasons.map(({ message }, place) => (
          <li key={place}>{message}</li>
        ))}
      </ul>
    </section>
  );
}

/** The blocks of this day's plan that a change of time zone moved to another day. */
function ElsewhereOnTheClock({ plan }: { plan: DayPlan }) {
  const elsewhere = plan.blocks.filter((block) => !isWithin(plan, block));
  if (elsewhere.length === 0) return null;
  return (
    <section aria-label="On another day" className={styles.section}>
      <p>In this day’s plan, but on another day since your time zone changed:</p>
      <ul>
        {elsewhere.map((block) => (
          <li key={block.id}>
            <Link to={blockAddress(plan.day, block.id)}>{block.title}</Link>,{" "}
            <When at={block.starts_at} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function AllDay({ plan }: { plan: DayPlan }) {
  if (plan.all_day_events.length === 0) return null;
  return (
    <ul aria-label="All day" className={styles.allDay}>
      {plan.all_day_events.map(({ id, title }) => (
        <li key={id}>
          <Link to={allDayAddress(plan.day, id)} className={styles.happening} data-kind="all-day">
            <KindIcon kind="all-day" />
            <span className={styles.title}>{title}</span>
            <span className={styles.kind}>{KIND_NAMES["all-day"]}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function hoursStyle(placed: MinuteSpan[]): CSSProperties {
  const { open, close } = hoursToDraw(placed);
  return { "--open": open, "--close": close } as CSSProperties;
}

/** The clock beside the columns. Everything in them says its own time. */
function Hours({ placed }: { placed: MinuteSpan[] }) {
  const { open, close } = hoursToDraw(placed);
  return (
    <div aria-hidden="true" className={styles.hours}>
      {Array.from({ length: close - open }, (_, place) => (
        <span key={place}>{`${(open + place).toString().padStart(2, "0")}:00`}</span>
      ))}
    </div>
  );
}

interface TimedProps {
  plan: DayPlan;
  placed: Placed[];
  /** Given where blocks can be dragged. */
  drag?: ColumnDrag | undefined;
}

function Timed({ plan, placed, drag }: TimedProps) {
  return (
    <ol ref={drag?.setColumn} aria-label="With a time" className={styles.timed}>
      {placed.map((each) => {
        const { from, to, lane, lanes } = each;
        const place = { "--from": from, "--to": to, "--lane": lane, "--lanes": lanes };
        return (
          <li
            key={`${each.address} ${each.startsAt}`}
            style={place as CSSProperties}
            {...drag?.propsOf(each)}
          >
            <Link
              to={each.address}
              className={styles.happening}
              data-kind={each.kind}
              data-short={to - from < 60 || undefined}
            >
              <KindIcon kind={each.kind} />
              <span className={styles.title}>{each.title}</span>
              <span className={styles.time}>{timeWithin(plan, each)}</span>
              <span className={styles.kind}>{KIND_NAMES[each.kind]}</span>
            </Link>
            {drag?.signOf(each)}
          </li>
        );
      })}
      {drag?.landing}
    </ol>
  );
}
