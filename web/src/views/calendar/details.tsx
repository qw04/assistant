import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../frame/problem-pages.tsx";
import type { Schemas } from "../../shared/api/client.ts";
import { Loaded } from "../../shared/loaded.tsx";
import { Page } from "../../shared/page.tsx";
import { dayAt, shownDay } from "../../shared/time.ts";
import styles from "./calendar.module.css";
import { daysQuery, importedCalendarQuery } from "./data.ts";
import { FixedEventInDay, SkippedWeek } from "./fixed/in-day.tsx";
import type { DayPlan } from "./happenings.ts";
import { KIND_NAMES } from "./kinds.tsx";
import { IMPORTED_ADDRESS } from "./imported/calendars.ts";
import { minutesInWords } from "./minutes-in-words.ts";
import { addressOf, dayNamed } from "./periods.ts";
import { ChangeBlock } from "./planning/change-block.tsx";
import { Span } from "./span.tsx";

interface DetailsProps<Thing> {
  title: string;
  /** Finds it in its day. It may have been moved or deleted since. */
  find: (plan: DayPlan, id: string | undefined) => Thing | undefined;
  /** What to show if it isn't in its day, in place of `gone`. */
  missing?: (plan: DayPlan, gone: ReactNode) => ReactNode;
  children: (thing: Thing, plan: DayPlan) => ReactNode;
}

/** A page about one thing in a day. What it shows comes from the day, so the two always agree. */
function DetailsPage<Thing>(props: DetailsProps<Thing>) {
  const { named = "" } = useParams();
  const day = dayNamed("day", named);
  return day === undefined ? <UnknownPage /> : <Details {...props} day={day} />;
}

function Details<Thing>({
  title,
  find,
  missing = (_, gone) => gone,
  children,
  day,
}: DetailsProps<Thing> & { day: string }) {
  const { id } = useParams();
  const plans = useQuery(daysQuery(day, day));
  return (
    <Page title={title}>
      <Link to={addressOf("day", day)}>{`Back to ${shownDay(day)}`}</Link>
      <Loaded from={plans}>
        {(loaded) =>
          loaded.map((plan) => {
            const thing = find(plan, id);
            return (
              <About key={plan.day} isThere={thing !== undefined}>
                {thing === undefined
                  ? missing(plan, <p>{`This is no longer in ${shownDay(day)}.`}</p>)
                  : children(thing, plan)}
              </About>
            );
          })
        }
      </Loaded>
    </Page>
  );
}

/** Keeps the focus when the thing leaves its day or comes back, and the button pressed goes. */
function About({ isThere, children }: { isThere: boolean; children: ReactNode }) {
  const place = useRef<HTMLDivElement>(null);
  const before = useRef(isThere);
  useEffect(() => {
    if (isThere !== before.current && document.activeElement === document.body) {
      place.current?.focus({ preventScroll: true });
    }
    before.current = isThere;
  }, [isThere]);
  return (
    <div ref={place} tabIndex={-1} className={styles.section}>
      {children}
    </div>
  );
}

export function BlockPage() {
  return (
    <DetailsPage title="Block" find={(plan, id) => plan.blocks.find((block) => block.id === id)}>
      {(block, plan) => {
        const reasons = plan.out_of_date_reasons.filter(({ block_id }) => block_id === block.id);
        return (
          <>
            <h2>{block.title}</h2>
            <p>
              <Span startsAt={block.starts_at} endsAt={block.ends_at} />
            </p>
            {reasons.length > 0 && (
              <div className={styles.notice}>
                <p>The day’s plan is out of date because of this block:</p>
                <ul>
                  {reasons.map(({ message }, place) => (
                    <li key={place}>{message}</li>
                  ))}
                </ul>
              </div>
            )}
            {block.pinned && <p>Pinned, so a new plan for the day has to keep it here.</p>}
            <HowItWent block={block} />
            <Link to={`/tasks/${block.task_id}`}>Open its task</Link>
            <ChangeBlock key={block.id} block={block} plan={plan} />
          </>
        );
      }}
    </DetailsPage>
  );
}

const OUTCOMES: Record<Schemas["Outcome"], string> = {
  done: "Done",
  need_more_time: "Needs more time",
  didnt_start: "Didn’t start",
};

function HowItWent({ block }: { block: Schemas["BlockOut"] }) {
  if (block.check_in === null)
    return <p>{`Planned for ${minutesInWords(block.planned_minutes)}.`}</p>;
  const { outcome, actual_minutes } = block.check_in;
  const took = actual_minutes === null ? "" : ` It took ${minutesInWords(actual_minutes)}.`;
  return (
    <p>{`${OUTCOMES[outcome]}.${took} Planned for ${minutesInWords(block.planned_minutes)}.`}</p>
  );
}

/** A fixed or imported event, on the day that this week of it starts. */
export function CommitmentPage() {
  const { id = "" } = useParams();
  return (
    <DetailsPage
      title="Event"
      find={(plan, id) =>
        plan.commitments.find(
          ({ commitment_id, starts_at }) =>
            commitment_id === id && dayAt(starts_at, plan.timezone) === plan.day,
        )
      }
      missing={(plan, gone) => <SkippedWeek id={id} plan={plan} gone={gone} />}
    >
      {(commitment) => (
        <>
          <h2>{commitment.title}</h2>
          <p>
            <Span startsAt={commitment.starts_at} endsAt={commitment.ends_at} />
          </p>
          {commitment.calendar_id === null ? (
            <FixedEventInDay occurrence={commitment} />
          ) : (
            <ImportedFrom kind="imported" calendarId={commitment.calendar_id} />
          )}
        </>
      )}
    </DetailsPage>
  );
}

export function AllDayEventPage() {
  return (
    <DetailsPage
      title="All-day event"
      find={(plan, id) => plan.all_day_events.find((event) => event.id === id)}
    >
      {({ title, calendar_id, first_day, last_day }) => (
        <>
          <h2>{title}</h2>
          <p>
            {first_day === last_day
              ? shownDay(first_day)
              : `${shownDay(first_day)} to ${shownDay(last_day)}`}
          </p>
          <ImportedFrom kind="all-day" calendarId={calendar_id} />
        </>
      )}
    </DetailsPage>
  );
}

function ImportedFrom({ kind, calendarId }: { kind: "imported" | "all-day"; calendarId: string }) {
  const calendar = useQuery(importedCalendarQuery(calendarId));
  return (
    <Loaded from={calendar}>
      {({ name }) => (
        <>
          <p>{`${KIND_NAMES[kind]} from the calendar “${name}”. It can only be changed there.`}</p>
          <Link to={IMPORTED_ADDRESS}>Imported calendars</Link>
        </>
      )}
    </Loaded>
  );
}
