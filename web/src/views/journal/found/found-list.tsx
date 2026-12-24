import type { ReactNode } from "react";

import { ActionCard } from "./action-card.tsx";
import type { Found } from "./data.ts";
import styles from "./found.module.css";
import { SuggestionCard } from "./suggestion-card.tsx";

/** What was found, each with the answers it can get. */
export function FoundList({
  found,
  label,
  none,
  linksToEntry = false,
}: {
  found: Found[];
  label: string;
  /** What to say if there is nothing. */
  none?: ReactNode;
  /** Whether each leads to its entry, on a page about more than one. */
  linksToEntry?: boolean;
}) {
  return (
    <div tabIndex={-1} className={styles.place}>
      {found.length === 0 ? (
        none
      ) : (
        <ul aria-label={label} className={styles.list}>
          {found.map((each) =>
            each.what === "action" ? (
              <ActionCard key={each.action.id} action={each.action} linksToEntry={linksToEntry} />
            ) : (
              <SuggestionCard
                key={each.suggestion.id}
                suggestion={each.suggestion}
                linksToEntry={linksToEntry}
              />
            ),
          )}
        </ul>
      )}
    </div>
  );
}
