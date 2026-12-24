import { type ReactNode, useRef } from "react";

import { Failure } from "./failure.tsx";
import styles from "./loaded.module.css";

interface Props<Data> {
  /** What `useQuery` or `useInfiniteQuery` gives. */
  from: {
    data: Data | undefined;
    error: Error | null;
    isPending: boolean;
    refetch: () => Promise<unknown>;
  };
  children: (data: Data) => ReactNode;
}

/** Shows what a query loaded. If it fails, what was loaded before stays, below the failure. */
export function Loaded<Data>({ from: query, children }: Props<Data>) {
  const place = useRef<HTMLDivElement>(null);
  return (
    <div ref={place} tabIndex={-1} className={styles.place}>
      <Failure
        of={query.error}
        onTryAgain={() => {
          place.current?.focus(); // the button goes away, and would take the focus with it
          void query.refetch();
        }}
      />
      {query.isPending && <p role="status">Loading…</p>}
      {query.data !== undefined && children(query.data)}
    </div>
  );
}
