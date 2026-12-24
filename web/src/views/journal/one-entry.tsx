import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router";

import { UnknownPage } from "../../frame/problem-pages.tsx";
import { ApiFailure } from "../../shared/api/failure.ts";
import { Loaded } from "../../shared/loaded.tsx";
import { Page } from "../../shared/page.tsx";
import look from "./look.module.css";
import { type Entry, entryQuery } from "./queries.ts";

/** A page about the entry in its address, with the way back to the list it was opened from. */
export function OneEntry({
  title,
  children,
}: {
  title: string;
  children: (entry: Entry) => ReactNode;
}) {
  const { entryId = "" } = useParams();
  const { search } = useLocation();
  const entry = useQuery(entryQuery(entryId));
  if (entry.error instanceof ApiFailure && [404, 422].includes(entry.error.status)) {
    return <UnknownPage />;
  }
  return (
    <Page title={title}>
      <Link to={{ pathname: "/journal", search }} className={look.back}>
        Back to the journal
      </Link>
      <Loaded from={entry}>{children}</Loaded>
    </Page>
  );
}
