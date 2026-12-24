/** One time that a fixed event happens, or would have: what its page in the calendar shows. */

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { When } from "../../../shared/owner-time.tsx";
import { dayAt, shownDay } from "../../../shared/time.ts";
import { useFocusKept } from "../../../shared/use-focus-kept.ts";
import styles from "../calendar.module.css";
import { commitmentQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import { KIND_NAMES } from "../kinds.tsx";
import { addDays } from "../periods.ts";
import { BringBack } from "./bring-back.tsx";
import { eventAddress, type FixedEvent, startOn, useSaveEvent } from "./events.ts";

export function FixedEventInDay({ occurrence }: { occurrence: Schemas["OccurrenceOut"] }) {
  const found = useQuery(commitmentQuery(occurrence.commitment_id));
  return (
    <>
      <p>{KIND_NAMES.fixed}, added by you. Plans work around it.</p>
      <Loaded from={found}>
        {(event) => (
          <div className={styles.section}>
            {event.repeats !== null && (
              <>
                <p>{everyWeek(event)}</p>
                <ThisWeek event={event} day={dayAt(occurrence.starts_at, event.timezone)} />
              </>
            )}
            <Link to={eventAddress(event.id)}>
              {event.repeats === null ? "Change or delete it" : "Change or delete every week"}
            </Link>
          </div>
        )}
      </Loaded>
    </>
  );
}

const everyWeek = ({ last_day }: FixedEvent) =>
  `Every week${last_day === null ? "" : `, until ${shownDay(last_day)}`}.`;

/** What can be done with the week of an event that starts on `day`, on the event's own clock. */
function ThisWeek({ event, day }: { event: FixedEvent; day: string }) {
  const say = useSay();
  const commitment_id = event.id;
  const skipping = useSaveEvent(
    () =>
      answer(
        api.PUT("/commitments/{commitment_id}/skipped-days/{day}", {
          params: { path: { commitment_id, day } },
        }),
      ),
    () => {
      say(`“${event.title}” skipped this week`);
    },
  );
  const ending = useSaveEvent(
    () =>
      answer(
        api.PATCH("/commitments/{commitment_id}", {
          params: { path: { commitment_id } },
          body: { last_day: day },
        }),
      ),
    () => {
      say(`“${event.title}” ends after this week`);
    },
  );
  const isLast = event.last_day !== null && event.last_day < addDays(day, 7);
  const place = useFocusKept(isLast ? 1 : 2);
  return (
    <div ref={place} tabIndex={-1} className={styles.section}>
      <Failure of={skipping.failure ?? ending.failure} />
      <div className={styles.actions}>
        <Button
          busy={skipping.busy}
          onClick={() => {
            skipping.save(undefined);
          }}
        >
          Skip this week
        </Button>
        {!isLast && (
          <Button
            busy={ending.busy}
            onClick={() => {
              ending.save(undefined);
            }}
          >
            End after this week
          </Button>
        )}
      </div>
    </div>
  );
}

interface SkippedProps {
  id: string;
  plan: DayPlan;
  /** What to show if no week of it was skipped here. */
  gone: ReactNode;
}

/** In place of an event that isn't in its day: the week that was skipped, to bring it back. */
export function SkippedWeek({ id, plan, gone }: SkippedProps) {
  const found = useQuery(commitmentQuery(id));
  // An imported event has no commitment of its own to find.
  if (found.error instanceof ApiFailure && found.error.isRefusal) return gone;
  return (
    <Loaded from={found}>
      {(event) => {
        const skipped = event.skipped_days.find(
          (day) => dayAt(startOn(event, day), plan.timezone) === plan.day,
        );
        if (skipped === undefined || event.deleted_at !== null) return gone;
        return (
          <div className={styles.section}>
            <h2>{event.title}</h2>
            <p>
              Skipped this week. It would have started <When at={startOn(event, skipped)} />.
            </p>
            <div>
              <BringBack event={event} day={skipped} />
            </div>
            <Link to={eventAddress(id)}>Change or delete every week</Link>
          </div>
        );
      }}
    </Loaded>
  );
}
