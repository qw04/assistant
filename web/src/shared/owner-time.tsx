import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";

import { answer, api } from "./api/client.ts";
import { instantAt, type Show, shown } from "./time.ts";

/** The owner's settings, which every view shares. Invalidate it after changing them. */
export const settingsQuery = queryOptions({
  queryKey: ["settings"],
  queryFn: () => answer(api.GET("/settings")),
});

/** The one way to show a moment: on the owner's clock, whatever the device is set to. */
export function When({ at, show = "day and time" }: { at: string; show?: Show }) {
  const settings = useQuery(settingsQuery);
  return <time dateTime={at}>{text()}</time>;

  function text() {
    if (settings.data) return shown(at, settings.data.timezone, show);
    // Without the owner's time zone, say which clock it is instead of showing a wrong time.
    return settings.isError ? `${shown(at, "UTC", show)} UTC` : "…";
  }
}

/**
 * Gives a function that turns what a `DateTimeField` holds into an instant for the API. It asks
 * for the time zone each time, because the owner may have changed it on another device.
 */
export function useInstantOf(): (clock: string) => Promise<string> {
  const client = useQueryClient();
  return async (clock) => {
    const { timezone } = await client.query(settingsQuery);
    return instantAt(clock, timezone);
  };
}
