import { queryOptions } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../../shared/api/client.ts";
import { CALENDAR_KEY, everyMinute } from "../data.ts";

export type ImportedCalendar = Schemas["CalendarOut"];

export const IMPORTED_ADDRESS = "/calendar/imported";

export const importedCalendarsQuery = queryOptions({
  queryKey: [...CALENDAR_KEY, "imported"],
  queryFn: () => answer(api.GET("/calendars")),
  refetchInterval: everyMinute,
});

/** What a file field takes. */
export const CALENDAR_FILES = ".ics,text/calendar";

/** Sends a file as it is, where the API's description knows its content only as text. */
export const asFile = (file: File) => ({
  body: "",
  bodySerializer: () => file,
  headers: { "Content-Type": "text/calendar" },
});
