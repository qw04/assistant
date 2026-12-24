import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { ApiFailure } from "../../shared/api/failure.ts";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { dayAt } from "../../shared/time.ts";
import { type Saving, useSave } from "../../shared/use-save.ts";

const MINUTE_MS = 60 * 1000;

/** Everything in the calendar has a key that starts like this. Invalidate it after a change. */
export const CALENDAR_KEY = ["calendar"] as const;

/**
 * How often an open page asks again, as calendars are read again. After a first load that failed,
 * asking again by itself would make its message come and go.
 */
export const everyMinute = ({ state }: { state: { data?: unknown } }) =>
  state.data !== undefined && MINUTE_MS;

/** Every day from the first to the last. */
export const daysQuery = (first: string, last: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "days", first, last],
    queryFn: () =>
      answer(api.GET("/day-plans", { params: { query: { first_day: first, last_day: last } } })),
    refetchInterval: everyMinute,
  });

/** What a day can be planned with: the tasks that wait, and the rules. */
export const inputsQuery = (day: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "inputs", day],
    queryFn: () => answer(api.GET("/day-plans/{day}/inputs", { params: { path: { day } } })),
    refetchInterval: everyMinute,
  });

/** Every version of a day's plan, oldest first. */
export const versionsQuery = (day: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "versions", day],
    queryFn: () => answer(api.GET("/day-plans/{day}/versions", { params: { path: { day } } })),
  });

export const commitmentQuery = (id: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "commitment", id],
    queryFn: () =>
      answer(api.GET("/commitments/{commitment_id}", { params: { path: { commitment_id: id } } })),
  });

export const importedCalendarQuery = (id: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "imported", id],
    queryFn: () =>
      answer(api.GET("/calendars/{calendar_id}", { params: { path: { calendar_id: id } } })),
  });

/**
 * Like `useSave`, for a change to what is in the calendar. The calendar then loads again, also when
 * the API refused: it was changed or deleted elsewhere, so what is on the screen is out of date.
 */
export function useSaveInCalendar<Input, Output>(
  send: (input: Input, id: string) => Promise<Output>,
  onSaved: (output: Output) => void,
): Saving<Input> {
  const queries = useQueryClient();
  const loadAgain = () => void queries.invalidateQueries({ queryKey: CALENDAR_KEY });
  return useSave(
    async (input: Input, id) => {
      try {
        return await send(input, id);
      } catch (error) {
        if (error instanceof ApiFailure && error.isRefusal) loadAgain();
        throw error;
      }
    },
    (output) => {
      onSaved(output);
      loadAgain();
    },
  );
}

/** The moment it is, to the minute, for as long as the page stays open. */
export function useNow(): string {
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(new Date().toISOString());
    }, MINUTE_MS);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return now;
}

/** On the device's clock. The API has the last word. */
export const hasStarted = ({ starts_at }: { starts_at: string }, now: string) =>
  Date.parse(starts_at) <= Date.parse(now);

/** The day it is on the owner's clock, also once midnight passes; undefined until that is known. */
export function useToday(): string | undefined {
  const now = useNow();
  const settings = useQuery(settingsQuery);
  return settings.data && dayAt(now, settings.data.timezone);
}
