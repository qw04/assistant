import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Failure } from "./failure.tsx";

interface Props<Data> {
  from: UseQueryResult<Data>;
  children: (data: Data) => ReactNode;
}

/** Shows what a query loaded. If it fails, what was loaded before stays, below the failure. */
export function Loaded<Data>({ from: query, children }: Props<Data>) {
  return (
    <>
      <Failure of={query.error} onTryAgain={() => void query.refetch()} />
      {query.isPending && <p role="status">Loading…</p>}
      {query.data !== undefined && children(query.data)}
    </>
  );
}
