import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";

import { answer, api } from "../../shared/api/client.ts";
import { Loaded } from "../../shared/loaded.tsx";
import { capitalised } from "./capitalised.ts";
import { Switch } from "./switch.tsx";

const addOnsQuery = queryOptions({
  queryKey: ["add-ons"],
  queryFn: () => answer(api.GET("/add-ons")),
});

export function AddOns() {
  const query = useQuery(addOnsQuery);
  const queries = useQueryClient();
  return (
    <Loaded from={query}>
      {(all) =>
        all.map(({ name, on }) => (
          <Switch
            key={name}
            label={capitalised(name)}
            hint="Turned off, what it holds is hidden and kept."
            on={on}
            send={(turnedOn) =>
              answer(
                api.PUT("/add-ons/{name}", { params: { path: { name } }, body: { on: turnedOn } }),
              )
            }
            onSaved={(saved) => {
              queries.setQueryData(addOnsQuery.queryKey, (before) =>
                before?.map((each) => (each.name === saved.name ? saved : each)),
              );
            }}
          />
        ))
      }
    </Loaded>
  );
}
