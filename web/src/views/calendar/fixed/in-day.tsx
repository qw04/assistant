/** One time that a fixed event happens, or would have: what its page in the calendar shows. */

import { useIsFetching, useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { Button } from "../../../shared/button.tsx";
import { Failure } from "../../../shared/failure.tsx";
import { Loaded } from "../../../shared/loaded.tsx";
import { useSay } from "../../../shared/messages.tsx";
import { When } from "../../../shared/owner-time.tsx";
import { dayAt } from "../../../shared/time.ts";
import { useFocusKept } from "../../../shared/use-focus-kept.ts";
import styles from "../calendar.module.css";
import { commitmentQuery, daysQuery } from "../data.ts";
import type { DayPlan } from "../happenings.ts";
import { KIND_NAMES } from "../kinds.tsx";
import { addDays } from "../periods.ts";
import { BringBack } from "./bring-back.tsx";
import { eventAddress, type FixedEvent, skippedWeeks, startOn, useSaveEvent } from "./events.ts";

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
                <p>
                  Every week
                  {event.last_day !== null && (
                    <>
                      , until <When at={startOn(event, event.last_day)} show="day" />
                    </>
                  )}
                  .
                </p>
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

/** What can be done with the week of an event that starts on `day`, on the event's own clock. */
function ThisWeek({ event, day }: { event: FixedEvent; day: string }) {
  const say = useSay();
  const commitment_id = event.id;
  const changing = useSaveEvent(
    (change: "skip" | "end") =>
      answer(
        change === "skip"
          ? api.PUT("/commitments/{commitment_id}/skipped-days/{day}", {
              params: { path: { commitment_id, day } },
            })
          : api.PATCH("/commitments/{commitment_id}", {
              params: { path: { commitment_id } },
              body: { last_day: day },
            }),
      ),
    (change) => {
      say(`“${event.title}” ${change === "skip" ? "skipped this week" : "ends after this week"}`);
    },
  );
  const isLast = event.last_day !== null && event.last_day < addDays(day, 7);
  const place = useFocusKept(isLast ? 1 : 2);
  return (
    <div ref={place} tabIndex={-1} className={styles.section}>
      <Failure of={changing.failure} />
      <div className={styles.actions}>
        <Button
          busy={changing.busy}
          onClick={() => {
            changing.save("skip");
          }}
        >
          Skip this week
        </Button>
        {!isLast && (
          <Button
            busy={changing.busy}
            onClick={() => {
              changing.save("end");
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
  const dayIsLoading = useIsFetching(daysQuery(plan.day, plan.day)) > 0;
  // An imported event has no commitment of its own to find.
  if (found.error instanceof ApiFailure && found.error.isRefusal) return gone;
  return (
    <Loaded from={found}>
      {(event) => {
        const skipped = skippedWeeks(event).find(
          (day) => dayAt(startOn(event, day), plan.timezone) === plan.day,
        );
        if (skipped === undefined || event.deleted_at !== null) {
          // Once it is back, the event is known to be before its day has loaded again.
          return dayIsLoading ? <p role="status">Loading…</p> : gone;
        }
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
