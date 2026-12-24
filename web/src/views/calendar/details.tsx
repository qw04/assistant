import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router";

import { UnknownPage } from "../../frame/problem-pages.tsx";
import type { Schemas } from "../../shared/api/client.ts";
import { Loaded } from "../../shared/loaded.tsx";
import { settingsQuery, When } from "../../shared/owner-time.tsx";
import { Page } from "../../shared/page.tsx";
import { dayAt, shownDay } from "../../shared/time.ts";
import styles from "./calendar.module.css";
import { daysQuery, commitmentQuery, importedCalendarQuery } from "./data.ts";
import type { DayPlan } from "./happenings.ts";
import { KIND_NAMES } from "./kinds.tsx";
import { minutesInWords } from "./minutes-in-words.ts";
import { addressOf, dayNamed } from "./periods.ts";
import { ChangeBlock } from "./planning/change-block.tsx";

interface DetailsProps<Thing> {
  title: string;
  /** Finds it in its day. It may have been moved or deleted since. */
  find: (plan: DayPlan, id: string | undefined) => Thing | undefined;
  children: (thing: Thing, plan: DayPlan) => ReactNode;
}

/** A page about one thing in a day. What it shows comes from the day, so the two always agree. */
function DetailsPage<Thing>(props: DetailsProps<Thing>) {
  const { named = "" } = useParams();
  const day = dayNamed("day", named);
  return day === undefined ? <UnknownPage /> : <Details {...props} day={day} />;
}

function Details<Thing>({ title, find, children, day }: DetailsProps<Thing> & { day: string }) {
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
              <div key={plan.day} className={styles.section}>
                {thing === undefined ? (
                  <p>{`This is no longer in ${shownDay(day)}.`}</p>
                ) : (
                  children(thing, plan)
                )}
              </div>
            );
          })
        }
      </Loaded>
    </Page>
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

/** A fixed or imported event. Changing fixed ones (#61) adds what can be done with it here. */
export function CommitmentPage() {
  return (
    <DetailsPage
      title="Event"
      find={(plan, id) =>
        plan.commitments.find(
          ({ commitment_id, starts_at }) =>
            commitment_id === id && dayAt(starts_at, plan.timezone) === plan.day,
        )
      }
    >
      {(commitment) => (
        <>
          <h2>{commitment.title}</h2>
          <p>
            <Span startsAt={commitment.starts_at} endsAt={commitment.ends_at} />
          </p>
          {commitment.calendar_id === null ? (
            <AddedByOwner id={commitment.commitment_id} />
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

function AddedByOwner({ id }: { id: string }) {
  const commitment = useQuery(commitmentQuery(id));
  return (
    <>
      <p>{KIND_NAMES.fixed}, added by you. Plans work around it.</p>
      <Loaded from={commitment}>
        {({ repeats, last_day }) =>
          repeats !== null && (
            <p>{`Every week${last_day === null ? "" : `, until ${shownDay(last_day)}`}.`}</p>
          )
        }
      </Loaded>
    </>
  );
}

function ImportedFrom({ kind, calendarId }: { kind: "imported" | "all-day"; calendarId: string }) {
  const calendar = useQuery(importedCalendarQuery(calendarId));
  return (
    <Loaded from={calendar}>
      {({ name }) => (
        <p>{`${KIND_NAMES[kind]} from the calendar “${name}”. It can only be changed there.`}</p>
      )}
    </Loaded>
  );
}

/** From when to when, with the day again only if it ends on another one. */
function Span({ startsAt, endsAt }: { startsAt: string; endsAt: string }) {
  const settings = useQuery(settingsQuery);
  if (startsAt === endsAt) return <When at={startsAt} />;
  const zone = settings.data?.timezone;
  const sameDay = zone !== undefined && dayAt(startsAt, zone) === dayAt(endsAt, zone);
  return (
    <>
      <When at={startsAt} /> to <When at={endsAt} show={sameDay ? "time" : "day and time"} />
    </>
  );
}
