import { queryOptions, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { answer, api } from "../../shared/api/client.ts";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { clockAt } from "../../shared/time.ts";

const MINUTE_MS = 60 * 1000;

/** Everything in the calendar has a key that starts like this. Invalidate it after a change. */
export const CALENDAR_KEY = ["calendar"] as const;

/** Every day from the first to the last. An open page asks again, as calendars are read again. */
export const daysQuery = (first: string, last: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "days", first, last],
    queryFn: () =>
      answer(api.GET("/day-plans", { params: { query: { first_day: first, last_day: last } } })),
    // After a first load that failed, asking again by itself would make its message come and go.
    refetchInterval: ({ state }) => state.data !== undefined && MINUTE_MS,
  });

export const eventQuery = (id: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "event", id],
    queryFn: () =>
      answer(api.GET("/commitments/{commitment_id}", { params: { path: { commitment_id: id } } })),
  });

export const importedCalendarQuery = (id: string) =>
  queryOptions({
    queryKey: [...CALENDAR_KEY, "imported", id],
    queryFn: () =>
      answer(api.GET("/calendars/{calendar_id}", { params: { path: { calendar_id: id } } })),
  });

/** The day it is on the owner's clock, also once midnight passes; undefined until that is known. */
export function useToday(): string | undefined {
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(new Date().toISOString());
    }, MINUTE_MS);
    return () => {
      clearInterval(timer);
    };
  }, []);
  const settings = useQuery(settingsQuery);
  return settings.data && clockAt(now, settings.data.timezone).slice(0, "2027-01-09".length);
}
