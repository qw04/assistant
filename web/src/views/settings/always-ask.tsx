import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";

import { answer, api } from "../../shared/api/client.ts";
import { Loaded } from "../../shared/loaded.tsx";
import { Switch } from "./switch.tsx";

const journalSettingsQuery = queryOptions({
  queryKey: ["settings", "journal"],
  queryFn: () => answer(api.GET("/settings/journal")),
});

export function AlwaysAsk() {
  const query = useQuery(journalSettingsQuery);
  const queries = useQueryClient();
  return (
    <Loaded from={query}>
      {({ always_ask }) => (
        <Switch
          label="Always ask first"
          hint="Nothing found in an entry becomes a task or reminder without your answer. What was already added stays."
          on={always_ask}
          send={(on) => answer(api.PATCH("/settings/journal", { body: { always_ask: on } }))}
          onSaved={(saved) => {
            queries.setQueryData(journalSettingsQuery.queryKey, saved);
          }}
        />
      )}
    </Loaded>
  );
}
