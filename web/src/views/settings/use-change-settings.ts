import { useQueryClient } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { settingsQuery } from "../../shared/owner-time.tsx";
import { type Saving, useSave } from "../../shared/use-save.ts";

/**
 * Saves some of the settings and leaves the others. `changeFrom` makes what the API takes from
 * what a form holds, and `onSaved` gets what the form held when it was sent.
 */
export function useChangeSettings<Held>(
  changeFrom: (held: Held) => Schemas["SettingsEditIn"],
  onSaved: (sent: Held) => void,
): Saving<Held> {
  const queries = useQueryClient();
  return useSave(
    async (sent: Held) => ({
      sent,
      saved: await answer(api.PATCH("/settings", { body: changeFrom(sent) })),
    }),
    ({ sent, saved }) => {
      queries.setQueryData(settingsQuery.queryKey, saved);
      void queries.invalidateQueries(); // any view can depend on them
      onSaved(sent);
    },
  );
}
