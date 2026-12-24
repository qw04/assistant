import { queryOptions } from "@tanstack/react-query";

import { answer, api } from "./api/client.ts";

/** The add-ons there are, and whether the owner has each one on. Settings changes them. */
export const addOnsQuery = queryOptions({
  queryKey: ["add-ons"],
  queryFn: () => answer(api.GET("/add-ons")),
});
