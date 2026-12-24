import { queryOptions, useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { useSay } from "../../shared/messages.tsx";
import { type Saving, useSave } from "../../shared/use-save.ts";

export type Reminder = Schemas["ReminderOut"];

/** How often an open page asks again, so that a reminder that fires moves by itself. */
const ASK_AGAIN_MS = 10_000;

/** After a first load that failed, asking again by itself would make its message come and go. */
const onceLoaded = ({ state }: { state: { data: unknown } }) =>
  state.data !== undefined && ASK_AGAIN_MS;

/** Every reminder. All pages of this view read from it, so they never disagree. */
export const remindersQuery = queryOptions({
  queryKey: ["reminders"],
  queryFn: () => answer(api.GET("/reminders")),
  refetchInterval: onceLoaded,
});

export const historyQuery = (id: string) =>
  queryOptions({
    queryKey: [...remindersQuery.queryKey, id, "history"],
    queryFn: () =>
      answer(
        api.GET("/reminders/{reminder_id}/history", { params: { path: { reminder_id: id } } }),
      ),
    refetchInterval: onceLoaded,
  });

export const STATUS_NAMES: Record<Reminder["status"], string> = {
  scheduled: "To come",
  fired: "Fired",
  completed: "Completed",
  cancelled: "Cancelled",
};

export function isOpen({ status }: Reminder): boolean {
  return status === "scheduled" || status === "fired";
}

export function kindOf({ block_id }: Reminder): string {
  return block_id === null ? "Quick reminder" : "Announces a block";
}

/** Gives a function that shows a reminder as the API just answered it, and then asks for the rest. */
export function useShowSaved(): (saved: Reminder) => void {
  const queries = useQueryClient();
  return (saved) => {
    queries.setQueryData(
      remindersQuery.queryKey,
      (all) => all && [...all.filter(({ id }) => id !== saved.id), saved],
    );
    void queries.invalidateQueries({ queryKey: remindersQuery.queryKey });
  };
}

/** Completes or cancels a reminder, for good. */
export function useFinish(id: string): Saving<"complete" | "cancel"> {
  const showSaved = useShowSaved();
  const say = useSay();
  const params = { params: { path: { reminder_id: id } } };
  return useSave(
    (how) =>
      answer(
        how === "complete"
          ? api.POST("/reminders/{reminder_id}/complete", params)
          : api.POST("/reminders/{reminder_id}/cancel", params),
      ),
    (finished) => {
      say(`Reminder ${finished.status}`);
      showSaved(finished);
    },
  );
}
