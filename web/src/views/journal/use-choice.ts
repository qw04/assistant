import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { entriesKey, type Entry, entryQuery } from "./queries.ts";

/**
 * Saves something about an entry as soon as it is chosen. `useSave` leaves out what comes while
 * it is busy, but here a quick second choice counts too: they are sent one after the other.
 */
export function useChoice<Choice>(
  { id }: Entry,
  what: string,
  send: (choice: Choice) => Promise<Entry>,
) {
  const queries = useQueryClient();
  const [saving, setSaving] = useState<{ choice: Choice }>();
  const { mutate, error } = useMutation({
    scope: { id: `${what} of ${id}` },
    mutationFn: send,
    onSuccess: (entry) => {
      queries.setQueryData(entryQuery(id).queryKey, entry);
    },
    onSettled: () => {
      // After a failure too: the answer may have been lost, but the choice saved.
      void queries.invalidateQueries({ queryKey: entriesKey });
    },
  });
  return {
    choose: (choice: Choice) => {
      setSaving({ choice });
      mutate(choice, {
        // Called for the last choice only.
        onSettled: () => {
          setSaving(undefined);
        },
      });
    },
    /** The choice that is being saved, if one is. */
    saving,
    failure: error,
  };
}
