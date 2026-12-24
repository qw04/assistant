import { queryOptions } from "@tanstack/react-query";

import { answer, api, type Schemas } from "../../shared/api/client.ts";
import { entriesKey } from "./queries.ts";

export type Category = Schemas["ListedCategoryOut"];

/** The owner's categories by name. A change to any entry can change how many each one has. */
export const categoriesQuery = queryOptions({
  queryKey: [...entriesKey, "categories"],
  queryFn: () => answer(api.GET("/categories")),
});
