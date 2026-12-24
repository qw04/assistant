import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import type { Filters } from "./filters.ts";

export type Entry = Schemas["EntryOut"];

const PAGE_SIZE = 30;

/** Everything read about entries. Invalidate it after changing one. */
export const entriesKey = ["entries"];

/** The entries that the filters let through, newest first, a page at a time. */
export function entriesQuery({ progress, from, to, quick }: Filters) {
  // The days can be given in either order.
  const [first, last] = from && to && to < from ? [to, from] : [from, to];
  return infiniteQueryOptions({
    queryKey: [...entriesKey, "list", progress, first, last, quick],
    queryFn: ({ pageParam: before }) =>
      answer(
        api.GET("/entries", {
          params: {
            query: {
              limit: PAGE_SIZE,
              include_quick: quick,
              ...(progress && { progress }),
              ...(first && { first_day: first }),
              ...(last && { last_day: last }),
              ...(before && { before }),
            },
          },
        }),
      ),
    initialPageParam: "",
    getNextPageParam: (page) => (page.length < PAGE_SIZE ? undefined : page.at(-1)?.id),
  });
}

/** One entry, even a deleted one. */
export function entryQuery(id: string) {
  return queryOptions({
    queryKey: [...entriesKey, "one", id],
    queryFn: () => answer(api.GET("/entries/{entry_id}", { params: { path: { entry_id: id } } })),
  });
}

export function saveText(id: string, text: string): Promise<Entry> {
  return answer(
    api.PATCH("/entries/{entry_id}", { params: { path: { entry_id: id } }, body: { text } }),
  );
}
