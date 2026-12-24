import type { DefaultOptions } from "@tanstack/react-query";
import createClient from "openapi-fetch";

import { ApiFailure, NoAnswer } from "./failure.ts";
import type { components, paths } from "./types.gen.ts";

/** The API's own names for what it takes and gives, such as `Schemas["ReminderOut"]`. */
export type Schemas = components["schemas"];

/** The API, with every address and field checked against its own description. */
export const api = createClient<paths>();

/** What the API answered. Throws an `ApiFailure` if it refused, `NoAnswer` if none came. */
export async function answer<Data>(
  request: Promise<{ data?: Data; error?: unknown; response: Response }>,
): Promise<Data> {
  const { data, error, response } = await request.catch((cause: unknown) => {
    throw new NoAnswer("the API gave no answer", { cause });
  });
  if (!response.ok) throw new ApiFailure(response.status, error);
  return data as Data; // the description says what a successful answer holds
}

export const queryDefaults: DefaultOptions = {
  queries: {
    networkMode: "always", // without a connection, fail and say so instead of waiting
    retry: (failures, error) => failures < 1 && !(error instanceof ApiFailure && error.isRefusal),
  },
  mutations: { networkMode: "always" },
};
