import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router";

import { Loaded } from "../../../shared/loaded.tsx";
import { Page } from "../../../shared/page.tsx";
import { BackLink } from "../back-link.tsx";
import look from "../look.module.css";
import { waitingQuery } from "./data.ts";
import { FoundList } from "./found-list.tsx";

const TITLE = "Waiting for your answer";

export function WaitingPage() {
  const waiting = useQuery(waitingQuery);
  return (
    <Page title={TITLE}>
      <BackLink />
      <Loaded from={waiting}>
        {(all) => (
          <FoundList
            found={all}
            label={TITLE}
            none={<p>Nothing is waiting for your answer.</p>}
            linksToEntry
          />
        )}
      </Loaded>
    </Page>
  );
}

/** Leads to what waits, and says how much. Not there if nothing does. */
export function WaitingLink() {
  const { data, isError } = useQuery(waitingQuery);
  const { search } = useLocation();
  if (data ? data.length === 0 : !isError) return null;
  return (
    <Link to={{ pathname: "waiting", search }} className={look.back}>
      {data ? `${TITLE} (${data.length.toString()})` : TITLE}
    </Link>
  );
}
