/** Fixed events, which the API calls commitments: where their pages are, and how they change. */

import { queryOptions, useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { ApiFailure } from "../../../shared/api/failure.ts";
import { clockAt, instantAt } from "../../../shared/time.ts";
import { type Saving, useSave } from "../../../shared/use-save.ts";
import { CALENDAR_KEY, commitmentQuery } from "../data.ts";

export type FixedEvent = Schemas["CommitmentOut"];

export const WEEKLY_EVENTS_ADDRESS = "/calendar/events";
export const eventAddress = (id: string) => `${WEEKLY_EVENTS_ADDRESS}/${id}`;
export const newEventAddress = (day: string) => `/calendar/day/${day}/new-event`;

export const fixedEventsQuery = queryOptions({
  queryKey: [...CALENDAR_KEY, "commitments"],
  queryFn: () => answer(api.GET("/commitments")),
});

/** When a weekly event starts, or would have, on a day of its own clock. */
export function startOn(event: FixedEvent, day: string): string {
  const time = clockAt(event.starts_at, event.timezone).slice(day.length);
  return instantAt(day + time, event.timezone);
}

/** Like `useSave`, for a new event or a change to one. Every page then shows it as it is now. */
export function useSaveEvent<Input>(
  send: (input: Input, id: string) => Promise<FixedEvent>,
  onSaved: (sent: Input, event: FixedEvent) => void,
): Saving<Input> {
  const queries = useQueryClient();
  const calendarChanged = () => queries.invalidateQueries({ queryKey: CALENDAR_KEY });
  return useSave(
    async (sent: Input, id) => {
      try {
        return { sent, event: await send(sent, id) };
      } catch (error) {
        // It was changed or deleted elsewhere, so what is on the screen may be out of date.
        if (error instanceof ApiFailure && error.isRefusal) void calendarChanged();
        throw error;
      }
    },
    ({ sent, event }) => {
      queries.setQueryData(commitmentQuery(event.id).queryKey, event);
      onSaved(sent, event);
      void calendarChanged();
    },
  );
}
