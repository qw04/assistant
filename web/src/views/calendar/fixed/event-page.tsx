import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { AskFirst } from "../../../shared/ask-first.tsx";
import { Form } from "../../../shared/form.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { settingsQuery, useInstantOf, When } from "../../../shared/owner-time.tsx";
import { Page } from "../../../shared/page.tsx";
import { clockAt, dayAt, shown, shownDay } from "../../../shared/time.ts";
import { useFocusKept } from "../../../shared/use-focus-kept.ts";
import styles from "../calendar.module.css";
import { commitmentQuery } from "../data.ts";
import { addressOf } from "../periods.ts";
import { useGoOnTo } from "../../../shared/use-go-on-to.ts";
import { BringBack } from "./bring-back.tsx";
import { EventFields, type Fields } from "./event-fields.tsx";
import {
  type FixedEvent,
  skippedWeeks,
  startOn,
  useSaveEvent,
  WEEKLY_EVENTS_ADDRESS,
} from "./events.ts";

/** A fixed event as a whole: for a weekly one, every week of it. */
export function EventPage() {
  const { id = "" } = useParams();
  const found = useQuery(commitmentQuery(id));
  const settings = useQuery(settingsQuery);
  return (
    <Page title={found.data?.title ?? "Event"}>
      <Loaded from={settings}>
        {({ timezone }) => (
          <Loaded from={found}>
            {(event) => <WholeEvent key={event.id} event={event} zone={timezone} />}
          </Loaded>
        )}
      </Loaded>
    </Page>
  );
}

interface Props {
  event: FixedEvent;
  /** The owner's time zone. */
  zone: string;
}

function WholeEvent({ event, zone }: Props) {
  const day = dayAt(event.starts_at, zone);
  const isWeekly = event.repeats !== null;
  const back = isWeekly ? WEEKLY_EVENTS_ADDRESS : addressOf("day", day);
  const page = useFocusKept(event.deleted_at === null ? 1 : 0);
  return (
    <div ref={page} tabIndex={-1} className={styles.sections}>
      <Link to={back}>{isWeekly ? "All weekly events" : `Back to ${shownDay(day)}`}</Link>
      {event.deleted_at !== null ? (
        <p>This event was deleted.</p>
      ) : (
        <>
          {isWeekly && (
            <p className={styles.careful}>
              What you save here changes every week, also those that are over. To move a single
              week, skip it in the calendar and add an event.
            </p>
          )}
          <EditEvent event={event} zone={zone} />
          {isWeekly && <SkippedWeeks event={event} zone={zone} />}
          <DeleteEvent event={event} back={back} />
        </>
      )}
    </div>
  );
}

function EditEvent({ event, zone }: Props) {
  // Only what the owner changed, as on a task's page. The rest shows the event as it is now.
  const [changes, setChanges] = useState<Partial<Fields>>({});
  const isWeekly = event.repeats !== null;
  const fields: Fields = {
    title: event.title,
    starts: clockAt(event.starts_at, zone),
    ends: clockAt(event.ends_at, zone),
    weekly: isWeekly,
    lastDay: event.last_day ?? "",
    ...changes,
  };
  const movesDay = fields.starts.slice(0, 10) !== dayAt(event.starts_at, zone);
  const say = useSay();
  const instantOf = useInstantOf();
  const saving = useSaveEvent(
    async (sent: Partial<Fields>) =>
      answer(
        api.PATCH("/commitments/{commitment_id}", {
          params: { path: { commitment_id: event.id } },
          body: await editToSend(sent, fields.weekly, instantOf),
        }),
      ),
    (sent) => {
      say("Event saved");
      setChanges((now) => without(now, sent));
    },
  );
  return (
    <Form
      action={isWeekly ? "Save every week" : "Save"}
      saving={saving}
      onSubmit={() => {
        if (Object.keys(changes).length === 0) say("Nothing to save: you changed nothing");
        else saving.save(changes);
      }}
    >
      <EventFields
        value={fields}
        onChange={(changed) => {
          setChanges((earlier) => ({ ...earlier, ...changed }));
        }}
        otherClock={
          isWeekly && event.timezone !== zone
            ? `This event keeps to the clock in ${event.timezone}.`
            : undefined
        }
      />
      {isWeekly &&
        fields.weekly &&
        movesDay &&
        fields.lastDay !== "" &&
        !("lastDay" in changes) && (
          <p>{`Its last day stays ${shownDay(fields.lastDay)}, whichever weekday you move it to.`}</p>
        )}
      {isWeekly && !fields.weekly && (
        <p>It will happen only once, when it first starts. Every other week goes.</p>
      )}
    </Form>
  );
}

/** What was changed again while the rest was being saved. */
function without(now: Partial<Fields>, saved: Partial<Fields>): Partial<Fields> {
  return Object.fromEntries(
    Object.entries(now).filter(([name, value]) => saved[name as keyof Fields] !== value),
  );
}

async function editToSend(
  { title, starts, ends, weekly, lastDay }: Partial<Fields>,
  isWeekly: boolean,
  instantOf: (clock: string) => Promise<string>,
): Promise<Schemas["CommitmentEditIn"]> {
  return {
    ...(title !== undefined && { title }),
    ...(starts !== undefined && { starts_at: await instantOf(starts) }),
    ...(ends !== undefined && { ends_at: await instantOf(ends) }),
    ...(weekly !== undefined && { repeats: weekly ? "weekly" : null }),
    // One that happens once has no last day, and the API takes it away by itself.
    ...(lastDay !== undefined && isWeekly && { last_day: lastDay || null }),
  };
}

function SkippedWeeks({ event, zone }: Props) {
  const weeks = skippedWeeks(event);
  const list = useFocusKept(weeks.length);
  return (
    <section ref={list} tabIndex={-1} aria-label="Skipped weeks" className={styles.section}>
      <h2>Skipped weeks</h2>
      {weeks.length === 0 ? (
        <p>None. Open a week in the calendar to skip it.</p>
      ) : (
        <ul className={styles.rows}>
          {weeks.map((day) => {
            const start = startOn(event, day);
            return (
              <li key={day} className={styles.row}>
                <p>
                  <When at={start} show="day" />
                </p>
                <BringBack
                  event={event}
                  day={day}
                  label={`Bring it back on ${shown(start, zone, "day")}`}
                />
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function DeleteEvent({ event, back }: { event: FixedEvent; back: string }) {
  const say = useSay();
  const goBack = useGoOnTo(back);
  const deleting = useSaveEvent(
    () =>
      answer(
        api.DELETE("/commitments/{commitment_id}", {
          params: { path: { commitment_id: event.id } },
        }),
      ),
    () => {
      say(`“${event.title}” deleted`);
      goBack();
    },
  );
  return (
    <div>
      <AskFirst
        action="Delete"
        question={`Delete “${event.title}”?`}
        keep="Keep it"
        saving={deleting}
        onConfirm={() => {
          deleting.save(undefined);
        }}
      >
        {event.repeats === null
          ? "It leaves your calendar, and plans can use its time."
          : "Every week of it leaves your calendar, also those that are over. To keep those, give it a last day instead."}
      </AskFirst>
    </div>
  );
}
