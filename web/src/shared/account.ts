import {
  type DefaultError,
  MutationCache,
  QueryCache,
  QueryClient,
  queryOptions,
} from "@tanstack/react-query";

import { answer, api, queryDefaults } from "./api/client.ts";
import { ApiFailure } from "./api/failure.ts";
import { openPageFor } from "./tabs.ts";

/** Who is signed in. Its error says that a sign-in has ended, and it then keeps who it was. */
export const accountQuery = queryOptions({
  queryKey: ["account"],
  queryFn: async () => {
    const account = await answer(api.GET("/account"));
    openPageFor(account.id); // before any view shows what this tab kept
    return account;
  },
});

export function isSignedOut(error: unknown): boolean {
  return error instanceof ApiFailure && error.status === 401;
}

/** The API's answer to a page that was opened by another account than is signed in now. */
function isSomeoneElses(error: unknown): boolean {
  return error instanceof ApiFailure && error.status === 412;
}

/** Whenever the API answers that the sign-in ended or changed, `accountQuery` finds out too. */
export function newQueryClient(): QueryClient {
  const check = (error: DefaultError) => {
    if (isSignedOut(error) || isSomeoneElses(error)) {
      void client.refetchQueries(accountQuery, { cancelRefetch: false });
    }
  };
  const client = new QueryClient({
    defaultOptions: queryDefaults,
    queryCache: new QueryCache({
      onError: (error, { queryKey }) => {
        if (queryKey[0] !== accountQuery.queryKey[0]) check(error);
      },
    }),
    mutationCache: new MutationCache({ onError: check }),
  });
  return client;
}

/** Where to go to sign in with Google, and then to a page of the app. */
export function googleAddress(then: string): string {
  return `/auth/google?${new URLSearchParams({ then }).toString()}`;
}
