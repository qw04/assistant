import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Link, useLocation } from "react-router";

import { Loaded } from "../../../shared/loaded.tsx";
import look from "../look.module.css";
import { foundInQuery } from "./data.ts";
import { FoundList } from "./found-list.tsx";
import styles from "./found.module.css";

/** What came from an entry, and the way to make more from it. */
export function FoundInEntry({ entryId }: { entryId: string }) {
  const id = useId();
  const { search } = useLocation();
  const found = useQuery(foundInQuery(entryId));
  return (
    <section aria-labelledby={id} className={styles.place}>
      <h2 id={id}>From this entry</h2>
      <Loaded from={found}>
        {(all) => <FoundList found={all} label="From this entry" none={<p>Nothing yet.</p>} />}
      </Loaded>
      <div>
        <Link to={{ pathname: `/journal/${entryId}/make`, search }} className={look.linkButton}>
          Make a task or reminder
        </Link>
      </div>
    </section>
  );
}
